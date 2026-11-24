"""
文件路径：zservices/training/rl_training_runtime_schedule.py
文件名：rl_training_runtime_schedule.py
文件职责：
- 承载 `rl_training_runtime.py` 中与训练安排、重复轮次证据及时间资格有关的纯 helper；
- 保持主 runtime 文件作为正式入口；
- 不直接参与模型训练或工件写入。
"""

from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import fields
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from config.unified_schema import RiskManagementConfig
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_SECTOR_CALIBRATION_BINDING_VERSION,
    RL_SERVING_DATE_SEMANTICS,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from share.utils.runtime_parse_utils import normalize_trader_type, safe_int, safe_str
from zservices.training.rl_training_runtime_tradability_helpers import validate_training_tradability_identity

READONLY_SCHEDULE_EXCEPTIONS = (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError)
JsonDict = dict[str, object]
JsonRows = list[JsonDict]
_POLICY_RAW_EXECUTION_IDENTITY_SCOPE = "named_seat_execution_input_sha256_v2"


def validate_evaluation_risk_config_snapshot(snapshot: object) -> JsonDict:
    """Return the effective config only after validating its persisted identity."""
    if not isinstance(snapshot, Mapping) or type(snapshot.get("schema_version")) is not int or snapshot.get("schema_version") != 1:
        raise ValueError("policy_raw_risk_snapshot_schema_invalid")
    config = snapshot.get("config")
    if not isinstance(config, dict) or not config or any(not isinstance(key, str) for key in config):
        raise ValueError("policy_raw_risk_snapshot_config_invalid")
    for field in fields(RiskManagementConfig):
        value = config.get(field.name)
        if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
            raise ValueError("policy_raw_risk_snapshot_config_incomplete_or_nonfinite")
    encoded = json.dumps(config, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if snapshot.get("config_sha256") != hashlib.sha256(encoded).hexdigest():
        raise ValueError("policy_raw_risk_snapshot_digest_invalid")
    return dict(config)


def validate_training_policy_config_snapshot(snapshot: object) -> JsonDict:
    """Validate the raw policy that actually fed the training environment."""
    if (not isinstance(snapshot, Mapping) or type(snapshot.get("schema_version")) is not int
            or snapshot.get("schema_version") != 1):
        raise ValueError("training_policy_snapshot_schema_invalid")
    config = snapshot.get("config")
    if not isinstance(config, dict) or not config or any(not isinstance(key, str) for key in config):
        raise ValueError("training_policy_snapshot_config_invalid")
    encoded = json.dumps(config, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    if snapshot.get("config_sha256") != hashlib.sha256(encoded).hexdigest():
        raise ValueError("training_policy_snapshot_digest_invalid")
    return deepcopy(config)


def _safe_int_value(value: object, default: int = 0) -> int:
    parsed = safe_int(value, default)
    return int(default if parsed is None else parsed)


def _dict_at(row: object, key: str) -> JsonDict:
    if not isinstance(row, Mapping):
        return {}
    value = row.get(key)
    return dict(value) if isinstance(value, Mapping) else {}


def _list_at(row: object, key: str) -> list[object]:
    if not isinstance(row, Mapping):
        return []
    value = row.get(key)
    return list(value) if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)) else []


def resolve_policy_raw_snapshot_input_digest(compare: object) -> str:
    """Validate the original generation receipt, without consulting live data."""
    if not isinstance(compare, Mapping):
        return ""
    receipt = _dict_at(compare, "evaluation_snapshot_input_receipt")
    if (receipt.get("schema_version") != "trad_data_snapshot_input_receipt_v1"
            or receipt.get("status") != "ready" or receipt.get("issues") != []
            or type(receipt.get("file_count")) is not int or receipt.get("file_count") != 1):
        return ""
    files = _list_at(receipt, "files")
    if len(files) != 1 or not isinstance(files[0], Mapping):
        return ""
    row = files[0]
    expected = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"}
    sha = row.get("sha256")
    size = row.get("size_bytes")
    if (row.get("family") != "snapshot_generation" or row.get("relative_path") != ".trad_snapshot_generation.json"
            or row.get("trade_date") != "" or row.get("required_columns") != [] or row.get("status") != "ready"
            or row.get("expected_json_values") != expected or row.get("observed_json_schema") != expected
            or not isinstance(size, int) or isinstance(size, bool) or size <= 0
            or not isinstance(sha, str) or len(sha) != 64 or any(char not in "0123456789abcdef" for char in sha)):
        return ""
    try:
        dates = [receipt.get("coverage_start_date"), receipt.get("coverage_end_date"),
                 compare.get("compare_window_start"), compare.get("compare_window_end")]
        if any(not isinstance(day, str) or len(day) != 10 for day in dates):
            return ""
        parsed = [date.fromisoformat(str(day)) for day in dates]
        if any(day.isoformat() != raw for day, raw in zip(parsed, dates, strict=True)):
            return ""
        if not parsed[0] < parsed[2] <= parsed[3] or parsed[1] != parsed[3]:
            return ""
        stable = {key: receipt.get(key) for key in ("schema_version", "coverage_start_date", "coverage_end_date", "files")}
        encoded = json.dumps(stable, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        return ""
    digest = hashlib.sha256(encoded).hexdigest()
    return digest if receipt.get("content_digest") == digest else ""


def market_env_versions_available_at_cutoff(
    *, versions: Sequence[str], cutoff: date, first_plan_day: date | None = None,
) -> bool:
    from zservices.market_env.daily_facts_runtime import resolve_market_env_model_context

    for version in dict.fromkeys(versions):
        if not version:
            return False
        context = resolve_market_env_model_context(version)
        if context.get("status") != "ready":
            return False
        try:
            fit_end = date.fromisoformat(str(context.get("model_training_sample_end_date") or "").strip())
            if fit_end > cutoff:
                return False
            if first_plan_day is not None:
                created = datetime.fromisoformat(str(context.get("model_created_at") or "").strip())
                if created.tzinfo is not None:
                    created = created.astimezone(ZoneInfo("Asia/Shanghai"))
                if created.date() >= first_plan_day:
                    return False
        except (ValueError, OverflowError):
            return False
    return True


def resolve_policy_raw_bound_market_env_digest(
    compare: object,
    *,
    evaluation_window_start: object | None = None,
    first_plan_date: str | None = None,
) -> str:
    """Validate facts and, for a bound plan date, historical model availability."""
    paired = _dict_at(compare, "bound_market_env")
    if set(paired) != {"challenger", "incumbent"}:
        return ""
    lanes = [_dict_at(paired, key) for key in ("challenger", "incumbent")]
    traders = set(lanes[0])
    if not traders or traders != set(lanes[1]) or not traders <= {"stable", "trend", "opportunistic", "explorer"}:
        return ""
    evaluation_start: date | None = None
    if evaluation_window_start is not None and str(evaluation_window_start).strip():
        try:
            evaluation_start = date.fromisoformat(str(evaluation_window_start).strip())
        except ValueError:
            return ""
    plan_day = _parse_iso_date(first_plan_date)
    if first_plan_date is not None and (
        plan_day is None or evaluation_start is None or plan_day >= evaluation_start
    ):
        return ""
    cutoff = plan_day or evaluation_start
    if cutoff is not None:
        versions = [
            str(value.get("model_version_id") or "").strip()
            for lane in lanes
            for value in lane.values()
            if isinstance(value, Mapping) and value.get("status") != "disabled"
        ]
        if not market_env_versions_available_at_cutoff(
            versions=versions, cutoff=cutoff, first_plan_day=plan_day,
        ):
            return ""
    for lane in lanes:
        for value in lane.values():
            if not isinstance(value, Mapping):
                return ""
            if value.get("status") == "disabled":
                if dict(value) != {"status": "disabled"}:
                    return ""
                continue
            if set(value) != {"model_version_id", "index_symbol", "range_start", "range_end", "frame"}:
                return ""
            if any(not isinstance(value.get(key), str) or not str(value[key]).strip()
                   for key in ("model_version_id", "index_symbol")):
                return ""
            try:
                start, end = value.get("range_start"), value.get("range_end")
                if not isinstance(start, str) or not isinstance(end, str):
                    return ""
                start_day, end_day = date.fromisoformat(start), date.fromisoformat(end)
                if start_day.isoformat() != start or end_day.isoformat() != end or start_day > end_day:
                    return ""
            except ValueError:
                return ""
            frame = _dict_at(value, "frame")
            sha = frame.get("sha256")
            if (set(frame) != {"stage", "contract_version", "sha256", "pandas_version", "symbol_count", "row_count", "column_count_min", "column_count_max", "covers"}
                    or frame.get("stage") != "replay_bound_market_env"
                    or frame.get("contract_version") != "pandas_hash_pandas_object_le_u64_active_basket_warmup_v2"
                    or not isinstance(frame.get("pandas_version"), str) or not str(frame["pandas_version"]).strip()
                    or not isinstance(sha, str) or len(sha) != 64 or any(char not in "0123456789abcdef" for char in sha)
                    or frame.get("covers") != ["symbol", "index", "columns", "dtype", "values"]):
                return ""
            counts = [frame.get(key) for key in ("symbol_count", "row_count", "column_count_min", "column_count_max")]
            if any(type(count) is not int or count <= 0 for count in counts):
                return ""
            if frame.get("symbol_count") != 1 or frame.get("column_count_min") != frame.get("column_count_max"):
                return ""
    try:
        encoded = json.dumps(paired, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        return ""
    return hashlib.sha256(encoded).hexdigest()



def _valid_daily_sector_calibration(day: str, row: object) -> bool:
    if not isinstance(row, Mapping) or set(row) != {
        "model_version_id", "manifest_sha256", "fit_end", "published_at",
        "heat_strength_high", "heat_strength_low",
    }:
        return False
    digest = row.get("manifest_sha256")
    version = row.get("model_version_id")
    if (not isinstance(digest, str) or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)
            or not isinstance(version, str) or not version):
        return False
    try:
        plan = date.fromisoformat(day)
        fit_end = date.fromisoformat(str(row["fit_end"]))
        published = datetime.fromisoformat(str(row["published_at"]))
        if (plan.isoformat() != day or fit_end > plan or published.tzinfo is None
                or published.astimezone(ZoneInfo("Asia/Shanghai")).date() >= plan):
            return False
        for key in ("heat_strength_high", "heat_strength_low"):
            value = row[key]
            if type(value) not in (int, float) or not math.isfinite(value):
                return False
    except (ValueError, OverflowError):
        return False
    return True


def resolve_policy_raw_sector_calibration_digest(compare: object) -> str:
    """Validate the consumed lane-local thresholds, including explicit unused."""
    paired = _dict_at(compare, "sector_calibration")
    if set(paired) != {"challenger", "incumbent"}:
        return ""
    lanes = [_dict_at(paired, key) for key in ("challenger", "incumbent")]
    traders = set(lanes[0])
    if not traders or traders != set(lanes[1]) or not traders <= {"stable", "trend", "opportunistic", "explorer"}:
        return ""
    expected_days: Sequence[object] = _list_at(compare, "replay_trading_days")
    shared_timeline: JsonDict = {}
    for lane in lanes:
        for value in lane.values():
            if not isinstance(value, Mapping):
                return ""
            if dict(value) == {"status": "unused"}:
                continue
            version = value.get("binding_version")
            if version == "legacy_runtime_plan_date_v1":
                if not expected_days and isinstance(compare, Mapping) and "replay_trading_days" not in compare:
                    expected_days = _resolve_policy_raw_execution_date_axis(compare)
                timeline = _dict_at(value, "by_plan_date")
                if (set(value) != {"binding_version", "by_plan_date"} or not timeline
                        or not expected_days or sorted(timeline) != expected_days
                        or (shared_timeline and timeline != shared_timeline)):
                    return ""
                if any(not _valid_daily_sector_calibration(day, row) for day, row in timeline.items()):
                    return ""
                shared_timeline = timeline
                continue
            if (set(value) != {"binding_version", "heat_strength_high", "heat_strength_low"}
                    or not isinstance(version, str)
                    or version not in {RL_SECTOR_CALIBRATION_BINDING_VERSION, "legacy_runtime_snapshot"}):
                return ""
            for key in ("heat_strength_high", "heat_strength_low"):
                number = value.get(key)
                if isinstance(number, bool) or not isinstance(number, int | float):
                    return ""
                try:
                    if not math.isfinite(number):
                        return ""
                except OverflowError:
                    return ""
    if shared_timeline and any(
        isinstance(value, Mapping) and value.get("binding_version") == "legacy_runtime_snapshot"
        for lane in lanes for value in lane.values()
    ):
        return ""
    try:
        encoded = json.dumps(paired, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        return ""
    return hashlib.sha256(encoded).hexdigest()


def resolve_policy_raw_execution_condition_digest(identity: object) -> str:
    """Validate the existing replay execution identity before using its digest."""
    if not isinstance(identity, Mapping) or identity.get("status") != "ok":
        return ""
    if identity.get("buy_quantity_contract_version") != BUY_QUANTITY_CONTRACT_VERSION:
        return ""
    transitions = _list_at(identity, "transition_market_identities")
    if identity.get("expected_transition_count") != 25 or len(transitions) != 25:
        return ""
    for key in ("identity_version", "execution_semantics", "cost_model_id", "calendar_digest"):
        if not isinstance(identity.get(key), str) or not identity[key]:
            return ""
    if "commission" not in identity or "slippage" not in identity:
        return ""
    try:
        validate_evaluation_risk_config_snapshot(identity.get("evaluation_risk_config_snapshot"))
        validate_training_policy_config_snapshot(identity.get("evaluation_policy_config_snapshot"))
    except (TypeError, ValueError, OverflowError):
        return ""
    required = ("plan_date", "execution_date", "universe_digest", "daily_digest", "limit_digest", "suspend_digest", "calendar_digest")
    if any(not isinstance(row, Mapping) or any(not row.get(key) for key in required) for row in transitions):
        return ""
    body = {key: value for key, value in identity.items()
            if key not in {"status", "reasons", "content_digest", "facts_only"}}
    try:
        encoded = json.dumps(body, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError):
        return ""
    digest = hashlib.sha256(encoded).hexdigest()
    return digest if identity.get("content_digest") == digest else ""


def _resolve_policy_raw_execution_date_axis(compare: Mapping[str, object]) -> list[str]:
    """Read the same 26-day axis from existing frozen T+1 evidence."""
    frozen = compare.get("shared_execution_condition_identity")
    if not resolve_policy_raw_execution_condition_digest(frozen):
        return []
    days: list[str] = []
    for row in _list_at(frozen, "transition_market_identities"):
        if not isinstance(row, Mapping):
            return []
        plan_text = row.get("plan_date")
        execution_text = row.get("execution_date")
        if not isinstance(plan_text, str) or not isinstance(execution_text, str):
            return []
        plan = _parse_iso_date(plan_text)
        execution = _parse_iso_date(execution_text)
        if (
            plan is None
            or execution is None
            or plan.isoformat() != plan_text
            or execution.isoformat() != execution_text
            or plan >= execution
        ):
            return []
        if not days:
            if execution_text != compare.get("compare_window_start"):
                return []
            days.append(plan_text)
        elif days[-1] != plan_text:
            return []
        days.append(execution_text)
    return days if days and days[-1] == compare.get("compare_window_end") else []


def resolve_recent_policy_raw_market_env_pit_digest(compare: Mapping[str, object]) -> str:
    """Qualify a persisted MarketEnv binding using the frozen execution transitions."""
    bound = _dict_at(compare, "bound_market_env")
    lanes = [_dict_at(bound, key) for key in ("challenger", "incumbent")]
    first_execution = compare.get("compare_window_start")
    if all(
        value == {"status": "disabled"} for lane in lanes for value in lane.values()
    ):
        return resolve_policy_raw_bound_market_env_digest(compare, evaluation_window_start=first_execution)

    days = _resolve_policy_raw_execution_date_axis(compare)
    if not days:
        return ""
    return resolve_policy_raw_bound_market_env_digest(
        compare, evaluation_window_start=first_execution, first_plan_date=days[0],
    )


def validate_policy_raw_paired_execution_conditions(
    *, challenger: Mapping[str, object], incumbent: Mapping[str, object],
    snapshot_receipt_required: bool = False,
) -> JsonDict:
    """Require both real replay lanes to use the same complete execution facts."""
    identities = [_dict_at(lane, "shared_execution_condition_identity") for lane in (challenger, incumbent)]
    digests = [resolve_policy_raw_execution_condition_digest(identity) for identity in identities]
    if not all(digests):
        return {"status": "error", "reason": "formal_reference_execution_condition_identity_invalid"}
    for lane in (challenger, incumbent):
        alignment = _dict_at(lane, "actual_execution_alignment")
        if alignment.get("status") != "ok" or alignment.get("checked_execution_day_count") != 25:
            return {"status": "error", "reason": "formal_reference_actual_execution_alignment_invalid"}
        # Current paired policy-RAW evidence must come from the V2 named-seat
        # receipt identity.  V1 remains readable for historical recovery, but
        # it cannot become new paired or promotion evidence.
        if alignment.get("execution_identity_scopes") != [
            _POLICY_RAW_EXECUTION_IDENTITY_SCOPE
        ]:
            return {
                "status": "error",
                "reason": "formal_reference_execution_identity_v2_required",
                "execution_identity_scopes": alignment.get("execution_identity_scopes"),
            }
    if digests[0] != digests[1]:
        return {"status": "error", "reason": "formal_reference_execution_condition_identity_mismatch"}
    result: JsonDict = {"status": "ok", "shared_execution_condition_identity": identities[0]}
    receipts = [_dict_at(lane, "evaluation_snapshot_input_receipt") for lane in (challenger, incumbent)]
    if any(receipts) or snapshot_receipt_required:
        snapshot_digests = [resolve_policy_raw_snapshot_input_digest(lane) for lane in (challenger, incumbent)]
        if not all(snapshot_digests):
            return {"status": "error", "reason": "formal_reference_snapshot_input_receipt_invalid"}
        if snapshot_digests[0] != snapshot_digests[1]:
            return {"status": "error", "reason": "formal_reference_snapshot_input_receipt_mismatch"}
        result["evaluation_snapshot_input_receipt"] = receipts[0]
    return result


def validate_formal_reference_paired_input_digests(
    *, challenger_frozen_inputs: Mapping[str, object], incumbent_frozen_inputs: Mapping[str, object],
    challenger_account_contract: Mapping[str, object], incumbent_account_contract: Mapping[str, object],
    challenger_execution_evidence: Mapping[str, object] | None = None,
    incumbent_execution_evidence: Mapping[str, object] | None = None,
    snapshot_receipt_required: bool = False,
) -> JsonDict:
    """Normalize both replay lanes once for all paired input consumers."""
    challenger_selector_digest = str(_dict_at(challenger_frozen_inputs, "selector_snapshot").get("content_digest") or "")
    incumbent_selector_digest = str(_dict_at(incumbent_frozen_inputs, "selector_snapshot").get("content_digest") or "")
    challenger_account_digest = str(_dict_at(challenger_frozen_inputs, "account_seed").get("content_digest") or "")
    incumbent_account_digest = str(_dict_at(incumbent_frozen_inputs, "account_seed").get("content_digest") or "")
    challenger_contract_version = str(challenger_account_contract.get("contract_version") or "")
    incumbent_contract_version = str(incumbent_account_contract.get("contract_version") or "")
    out: JsonDict = {
        "status": "ok",
        "selector_snapshot_content_digest": challenger_selector_digest,
        "account_seed_content_digest": challenger_account_digest,
        "challenger_selector_snapshot_content_digest": challenger_selector_digest,
        "incumbent_selector_snapshot_content_digest": incumbent_selector_digest,
        "challenger_account_seed_content_digest": challenger_account_digest,
        "incumbent_account_seed_content_digest": incumbent_account_digest,
        "account_seed_contract_version": challenger_contract_version,
        "challenger_account_seed_contract_version": challenger_contract_version,
        "incumbent_account_seed_contract_version": incumbent_contract_version,
        "facts_only": True,
    }
    if (challenger_account_contract.get("status") != "ok" or incumbent_account_contract.get("status") != "ok"
            or challenger_contract_version != POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
            or incumbent_contract_version != POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION):
        return {**out, "status": "error", "reason": "formal_reference_equal_seat_account_contract_invalid"}
    if not all((challenger_selector_digest, incumbent_selector_digest, challenger_account_digest, incumbent_account_digest)):
        return {**out, "status": "error", "reason": "formal_reference_paired_input_digest_missing"}
    if challenger_selector_digest != incumbent_selector_digest or challenger_account_digest != incumbent_account_digest:
        return {**out, "status": "error", "reason": "formal_reference_paired_input_digest_mismatch"}
    out.update(validate_policy_raw_paired_execution_conditions(
        challenger=challenger_execution_evidence or {}, incumbent=incumbent_execution_evidence or {},
        snapshot_receipt_required=snapshot_receipt_required,
    ))
    return out


def extract_policy_raw_consensus_identity(summary: object) -> JsonDict:
    """Normalize the policy RAW facts shared by seed launch and consensus gates."""
    node = dict(summary) if isinstance(summary, Mapping) else {}
    compare = _dict_at(node, "policy_raw_compare")
    if not compare and (
        str(node.get("evaluation_target_source") or "") == "policy_raw_seat_local"
        or bool(str(node.get("status") or "").strip())
        or bool(str(node.get("winner") or "").strip())
    ):
        compare = node
    rolling_account = _dict_at(compare, "rolling_research_account_evidence")
    execution_evidence = _dict_at(compare, "policy_raw_execution_evidence")
    if not execution_evidence:
        execution_evidence = _dict_at(compare, "formal_reference_eval")
    if not execution_evidence:
        summary = _dict_at(compare, "compare_summary")
        execution_evidence = _dict_at(summary, "policy_raw_execution_evidence")
        if not execution_evidence:
            execution_evidence = _dict_at(summary, "formal_reference_eval")
    alignment = _dict_at(execution_evidence, "actual_execution_alignment")
    execution_identity_scopes = alignment.get("execution_identity_scopes")
    if not isinstance(execution_identity_scopes, list):
        execution_identity_scopes = []
    execution_identity_scopes = [str(scope) for scope in execution_identity_scopes if str(scope).strip()]
    return {
        "status": str(compare.get("status") or ""),
        "winner": str(compare.get("winner") or ""),
        "promotion_metric_scope": str(compare.get("promotion_metric_scope") or ""),
        "rl_serving_date_semantics": str(compare.get("rl_serving_date_semantics") or ""),
        "shared_execution_condition_content_digest": resolve_policy_raw_execution_condition_digest(
            compare.get("shared_execution_condition_identity")
        ),
        "execution_identity_scopes": execution_identity_scopes,
        "evaluation_snapshot_input_content_digest": resolve_policy_raw_snapshot_input_digest(compare),
        # Identity extraction remains a pure, historical-readable shape check.
        # PIT model-cutoff validation belongs to qualification consumers below.
        "bound_market_env_content_digest": resolve_policy_raw_bound_market_env_digest(compare),
        "sector_calibration_content_digest": resolve_policy_raw_sector_calibration_digest(compare),
        "incumbent_artifact_id": str(compare.get("incumbent_artifact_id") or ""),
        "window_start": str(compare.get("compare_window_start") or ""),
        "window_end": str(compare.get("compare_window_end") or ""),
        "account_seed_content_digest": str(compare.get("account_seed_content_digest") or ""),
        "account_seed_contract_version": str(
            compare.get("account_seed_contract_version") or ""
        ),
        "selector_snapshot_content_digest": str(
            compare.get("selector_snapshot_content_digest") or ""
        ),
        "rolling_account_status": str(rolling_account.get("status") or ""),
        "rolling_account_semantics_version": str(
            rolling_account.get("semantics_version") or ""
        ),
        "rolling_account_effective_execution_day_count": _safe_int_value(
            rolling_account.get("effective_execution_day_count"), 0
        ),
        "rolling_account_continuity_contract_digest": str(
            rolling_account.get("continuity_contract_digest") or ""
        ),
    }


def normalize_training_schedule_mode(raw: object) -> str:
    mode = str(safe_str(raw)).lower()
    if mode == "regression":
        return "formal"
    if mode in {"formal", "smoke"}:
        return mode
    return "formal"


def resolve_training_repeat_runs(*, metadata: Mapping[str, object] | None, mode: str | None = None) -> int:
    meta = metadata if isinstance(metadata, Mapping) else {}
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    mode_key = f"{normalized_mode}_repeat_runs"
    fallback = _safe_int_value(meta.get("repeat_runs"), 1)
    value = _safe_int_value(meta.get(mode_key), fallback)
    if normalized_mode == "formal" and value > 2:
        raise ValueError("formal_repeat_runs_must_be_one_or_two")
    return max(1, min(16, int(value)))


def resolve_training_repeat_seed_stride(metadata: Mapping[str, object] | None) -> int:
    meta = metadata if isinstance(metadata, Mapping) else {}
    value = _safe_int_value(meta.get("repeat_seed_stride"), 1)
    return max(1, min(100_000, int(value)))


def normalize_repeat_selection_mode(raw: object) -> str:
    mode = str(safe_str(raw)).strip().lower()
    if mode in {"same_pool", "new_pool"}:
        return mode
    return "new_pool"


def _has_explicit_same_pool_reuse_metadata(meta: Mapping[str, object], normalized_mode: str) -> bool:
    mode_key = f"{normalized_mode}_repeat_selection_mode"
    requested_mode = meta.get(mode_key)
    if requested_mode is None:
        requested_mode = meta.get("repeat_selection_mode")
    if normalize_repeat_selection_mode(requested_mode) != "same_pool":
        return False
    selection_reuse_run_id = str(safe_str(meta.get("selection_reuse_run_id"))).strip()
    selection_artifact_path = str(safe_str(meta.get("selection_artifact_path"))).strip()
    return bool(selection_reuse_run_id or selection_artifact_path)


def resolve_training_repeat_selection_mode(
    *,
    metadata: Mapping[str, object] | None,
    mode: str | None = None,
    repeat_index: int | None = None,
) -> str:
    meta = metadata if isinstance(metadata, Mapping) else {}
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    normalized_repeat_index = _safe_int_value(repeat_index, 1)
    if normalized_repeat_index <= 1 and _has_explicit_same_pool_reuse_metadata(meta, normalized_mode):
        return "same_pool"
    if normalized_repeat_index <= 1:
        return "new_pool"
    mode_key = f"{normalized_mode}_repeat_selection_mode"
    raw = meta.get(mode_key)
    if raw is None:
        raw = meta.get("repeat_selection_mode")
    return normalize_repeat_selection_mode(raw)


def build_training_schedule_arrangement_summary(
    *,
    trader_type: str,
    mode: str,
    repeat_runs: int,
    repeat_seed_stride: int,
    goal_summary: str = "",
) -> str:
    summary = (
        f"训练安排={normalize_training_schedule_mode(mode)}×{int(repeat_runs)}轮"
        f"｜seed步进={int(repeat_seed_stride)}"
        f"｜trader={normalize_trader_type(trader_type)}"
    )
    goal = str(safe_str(goal_summary))
    if goal:
        summary = f"{summary}｜目标={goal}"
    return summary


def build_training_repeat_metadata(
    *,
    trader_type: str,
    normalized_mode: str,
    base_metadata: Mapping[str, object],
    base_seed: int,
    repeat_index: int,
    repeat_total: int,
    repeat_seed_stride: int,
    repeat_selection_mode: str,
    repeat_group_id: str,
) -> tuple[int, JsonDict]:
    seed_offset = int((repeat_index - 1) * repeat_seed_stride)
    seed = int(base_seed + seed_offset)
    goal_summary = safe_str(base_metadata.get("schedule_goal_summary") or base_metadata.get("training_arrangement_goal"))
    arrangement_summary = build_training_schedule_arrangement_summary(
        trader_type=trader_type,
        mode=normalized_mode,
        repeat_runs=repeat_total,
        repeat_seed_stride=repeat_seed_stride,
        goal_summary=goal_summary,
    )
    run_meta = dict(base_metadata)
    run_meta["seed"] = int(seed)
    run_meta["schedule_mode"] = str(normalized_mode)
    run_meta["mode"] = str(normalized_mode)
    run_meta["repeat_index"] = int(repeat_index)
    run_meta["repeat_total"] = int(repeat_total)
    run_meta["repeat_seed_offset"] = int(seed_offset)
    run_meta["repeat_seed_stride"] = int(repeat_seed_stride)
    run_meta["repeat_selection_mode"] = str(repeat_selection_mode)
    run_meta["repeat_group_id"] = str(repeat_group_id)
    run_meta["schedule_execution_context"] = f"{normalized_mode}_repeat_{repeat_index}_of_{repeat_total}"
    run_meta["training_schedule_arrangement"] = {
        "mode": str(normalized_mode),
        "trader_type": str(normalize_trader_type(trader_type)),
        "repeat_runs": int(repeat_total),
        "repeat_seed_stride": int(repeat_seed_stride),
        "repeat_selection_mode": str(repeat_selection_mode),
        "repeat_group_id": str(repeat_group_id),
        "base_seed": int(base_seed),
        "goal_summary": str(goal_summary),
        "summary_line": str(arrangement_summary),
    }
    run_meta["training_schedule_arrangement_summary"] = str(arrangement_summary)
    return seed, run_meta


def build_training_repeat_plan(
    *,
    trader_type: str,
    mode: str,
    base_seed: int,
    metadata: Mapping[str, object] | None,
    repeat_group_id: str,
) -> JsonRows:
    meta = dict(metadata or {})
    normalized_mode = normalize_training_schedule_mode(mode or meta.get("schedule_mode") or meta.get("mode"))
    repeat_runs = resolve_training_repeat_runs(metadata=meta, mode=normalized_mode)
    repeat_seed_stride = resolve_training_repeat_seed_stride(meta)
    plan: JsonRows = []
    for index in range(repeat_runs):
        repeat_selection_mode = resolve_training_repeat_selection_mode(
            metadata=meta,
            mode=normalized_mode,
            repeat_index=int(index + 1),
        )
        seed, run_meta = build_training_repeat_metadata(
            trader_type=trader_type,
            normalized_mode=normalized_mode,
            base_metadata=meta,
            base_seed=base_seed,
            repeat_index=int(index + 1),
            repeat_total=repeat_runs,
            repeat_seed_stride=repeat_seed_stride,
            repeat_selection_mode=repeat_selection_mode,
            repeat_group_id=repeat_group_id,
        )
        if normalized_mode == "formal":
            # Recent paired F25D is the default timely promotion evidence.
            if not str(run_meta.get("promotion_metric_scope") or "").strip():
                run_meta["promotion_metric_scope"] = "recent_fair25d"
            if repeat_runs < 2:
                run_meta["registry_write_enabled"] = False
                run_meta["registry_write_disabled_reason"] = "formal_requires_cross_seed_confirmation"
            else:
                run_meta["formal_repeat_confirmation_required"] = True
                run_meta["formal_repeat_promotion_final"] = bool(index + 1 == repeat_runs)
                if index + 1 < repeat_runs:
                    run_meta["registry_write_enabled"] = False
                    run_meta["registry_write_deferred_reason"] = (
                        "formal_repeat_waits_for_cross_seed_consensus"
                    )
                else:
                    release_lane = str(run_meta.get("training_release_lane") or "").strip().lower()
                    diagnostic_only = bool(run_meta.get("diagnostic_only"))
                    research_only = bool(run_meta.get("research_only")) or release_lane == "research_only"
                    if diagnostic_only or research_only:
                        run_meta["registry_write_enabled"] = False
                        run_meta["registry_write_disabled_reason"] = (
                            "diagnostic_or_research_schedule_forbids_registry_write"
                        )
                    else:
                        # The final repeat still has to pass the runtime registry
                        # gate; enable only that repeat to perform the atomic
                        # incumbent and serving publication after consensus.
                        run_meta["registry_write_enabled"] = True
                        run_meta.pop("registry_write_deferred_reason", None)
        plan.append(
            {
                "repeat_index": int(index + 1),
                "repeat_total": int(repeat_runs),
                "repeat_seed_offset": _safe_int_value(run_meta.get("repeat_seed_offset"), 0),
                "repeat_seed_stride": int(repeat_seed_stride),
                "seed": int(seed),
                "repeat_selection_mode": str(repeat_selection_mode),
                "repeat_group_id": str(repeat_group_id),
                "schedule_execution_context": str(run_meta["schedule_execution_context"]),
                "extra_metadata": run_meta,
            }
        )
    return plan


def primary_policy_raw_repeat_preliminary_passed(*, result: Mapping[str, object]) -> bool:
    """Return whether repeat 1 earned an independent-seed confirmation run."""
    if result.get("success") is not True:
        return False
    promotion = _dict_at(result, "promotion_decision")
    policy_raw_compare = _dict_at(promotion, "policy_raw_compare")
    qualification = resolve_policy_raw_qualification_facts(policy_raw_compare)
    if qualification.get("can_be_used_for_model_promotion") is not True:
        return False
    identity = extract_policy_raw_consensus_identity(policy_raw_compare)
    if identity.get("execution_identity_scopes") != [_POLICY_RAW_EXECUTION_IDENTITY_SCOPE]:
        return False
    pit_market_env_digest = resolve_recent_policy_raw_market_env_pit_digest(policy_raw_compare)
    manifest = _read_manifest_payload(str(result.get("manifest_path") or ""))
    metadata = _dict_at(manifest, "metadata")
    training_date = _parse_iso_date(metadata.get("as_of_date"))
    if training_date is None or _parse_iso_date(manifest.get("as_of_date")) != training_date:
        return False
    summary = _dict_at(policy_raw_compare, "compare_summary") or _extract_compare_summary(result)
    promotion_scope = str(identity.get("promotion_metric_scope") or "")
    compare_recent_facts = _dict_at(policy_raw_compare, "promotion_metric_scope_facts")
    summary_recent_facts = _dict_at(summary, "promotion_metric_scope_facts")
    recent_facts = compare_recent_facts or summary_recent_facts
    promotion_scope_status = (
        _resolve_recent_fair25d_freshness_status(
            {
                **dict(summary),
                "compare_window_start": str(identity.get("window_start") or ""),
                "compare_window_end": str(identity.get("window_end") or ""),
                "promotion_metric_scope_facts": recent_facts,
            }
        )[0]
        if promotion_scope == "recent_fair25d"
        else "unavailable"
    )
    fact_training_date = _parse_iso_date(recent_facts.get("training_as_of_date"))
    fact_window_start = _parse_iso_date(recent_facts.get("evaluation_window_start"))
    fact_window_end = _parse_iso_date(
        recent_facts.get("evaluation_end") or recent_facts.get("compare_window_end")
    )
    identity_window_start = _parse_iso_date(identity.get("window_start"))
    identity_window_end = _parse_iso_date(identity.get("window_end"))
    if (
        fact_training_date != training_date
        or fact_window_start != identity_window_start
        or fact_window_end != identity_window_end
        or identity_window_start is None
        or identity_window_end is None
    ):
        promotion_scope_status = "unavailable"
    if compare_recent_facts and summary_recent_facts and compare_recent_facts != summary_recent_facts:
        promotion_scope_status = "unavailable"
    temporal_status = _resolve_formal_temporal_oos_status(
        summary,
        training_as_of_date=training_date,
        policy_raw_compare=policy_raw_compare,
        strict_recent_identity=True,
    )
    if temporal_status not in {"ok", "research_current_overlap"}:
        promotion_scope_status = "unavailable"
    if (
        promotion_scope == "recent_fair25d"
        and str(recent_facts.get("evaluation_end") or recent_facts.get("compare_window_end") or "")
        != str(identity.get("window_end") or "")
    ):
        promotion_scope_status = "unavailable"
    return bool(
        str(identity.get("status") or "") == "ready"
        and str(identity.get("winner") or "") == "challenger"
        and promotion_scope_status == "ok"
        and promotion_scope == "recent_fair25d"
        and str(identity.get("rl_serving_date_semantics") or "") == RL_SERVING_DATE_SEMANTICS
        and bool(identity.get("shared_execution_condition_content_digest"))
        and bool(identity.get("evaluation_snapshot_input_content_digest"))
        and bool(pit_market_env_digest)
        and pit_market_env_digest == identity.get("bound_market_env_content_digest")
        and bool(identity.get("sector_calibration_content_digest"))
        and bool(str(identity.get("incumbent_artifact_id") or "").strip())
        and bool(str(identity.get("window_start") or "").strip())
        and bool(str(identity.get("window_end") or "").strip())
        and bool(str(identity.get("account_seed_content_digest") or "").strip())
        and str(identity.get("account_seed_contract_version") or "")
        == POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
        and bool(str(identity.get("selector_snapshot_content_digest") or "").strip())
        and str(identity.get("rolling_account_status") or "") == "ok"
        and str(identity.get("rolling_account_semantics_version") or "")
        == "account_epoch_events_continuous_t1_v1"
        and _safe_int_value(
            identity.get("rolling_account_effective_execution_day_count"), 0
        )
        == 25
        and bool(
            str(identity.get("rolling_account_continuity_contract_digest") or "").strip()
        )
    )


def validate_cross_seed_training_risk_identity(*, current: object, prior: object) -> None:
    """Validate actual training inputs, including the both-missing case."""
    configs = []
    for label, snapshot in (("prior", prior), ("current", current)):
        try:
            configs.append(validate_evaluation_risk_config_snapshot(snapshot))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"formal_repeat_training_risk_snapshot_invalid:{label}") from exc
    if configs[0] != configs[1]:
        raise ValueError("formal_repeat_training_risk_snapshot_mismatch")


def validate_cross_seed_training_policy_identity(*, current: object, prior: object) -> None:
    configs = []
    for label, snapshot in (("prior", prior), ("current", current)):
        try:
            configs.append(validate_training_policy_config_snapshot(snapshot))
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(f"formal_repeat_training_policy_snapshot_invalid:{label}") from exc
    if configs[0] != configs[1]:
        raise ValueError("formal_repeat_training_policy_snapshot_mismatch")


def validate_cross_seed_training_input_identity(*, current: Mapping[str, object], prior: Mapping[str, object]) -> None:
    validate_cross_seed_training_risk_identity(
        current=current.get("training_risk_config_snapshot"), prior=prior.get("training_risk_config_snapshot"),
    )
    validate_cross_seed_training_policy_identity(
        current=current.get("training_policy_config_snapshot"), prior=prior.get("training_policy_config_snapshot"),
    )
    execution = [validate_training_tradability_identity(_dict_at(item, "prepared_training_data_identity").get("execution_facts"))
                 for item in (prior, current)]
    if execution[0] != execution[1]:
        raise ValueError("formal_repeat_training_execution_facts_mismatch")


def build_training_selection_identity(*, meta: Mapping[str, object]) -> JsonDict:
    """Bind effective symbols and feature semantics, excluding run-local paths."""
    observation_contract = _dict_at(meta, "observation_contract")
    broad_count = meta.get("broad_symbol_count")
    fine_count = meta.get("fine_symbol_count")
    risk_snapshot = _dict_at(meta, "training_risk_config_snapshot")
    policy_snapshot = _dict_at(meta, "training_policy_config_snapshot")
    return {
        "candidate_snapshot_kind": str(meta.get("candidate_snapshot_kind") or ""),
        "candidate_snapshot_as_of_date": str(
            meta.get("candidate_snapshot_as_of_date") or ""
        ),
        "candidate_generation_version_id": str(
            meta.get("candidate_generation_version_id") or ""
        ),
        "candidate_stock_selector_version_id": str(
            meta.get("candidate_stock_selector_version_id") or ""
        ),
        "broad_symbols_hash": str(meta.get("broad_symbols_hash") or ""),
        "fine_symbols_hash": str(meta.get("fine_symbols_hash") or ""),
        "broad_symbol_count": _safe_int_value(broad_count, 0) if isinstance(broad_count, int | str) else 0,
        "fine_symbol_count": _safe_int_value(fine_count, 0) if isinstance(fine_count, int | str) else 0,
        "fine_selection_policy": _dict_at(meta, "fine_selection_policy"),
        "active_symbol_permutation_policy": str(
            meta.get("active_symbol_permutation_policy_effective")
            or meta.get("active_symbol_permutation_policy")
            or ""
        ),
        "observation_schema_version": str(
            meta.get("observation_schema_version")
            or observation_contract.get("schema_version")
            or ""
        ),
        "observation_feature_set_id": str(
            observation_contract.get("feature_set_id") or ""
        ),
        "prepared_training_data_identity": _dict_at(meta, "prepared_training_data_identity"),
        "training_risk_config_snapshot": {
            key: deepcopy(risk_snapshot[key])
            for key in ("schema_version", "config", "config_sha256") if key in risk_snapshot
        },
        "training_policy_config_snapshot": {
            key: deepcopy(policy_snapshot[key])
            for key in ("schema_version", "config", "config_sha256") if key in policy_snapshot
        },
    }


def build_relative_cross_seed_prior(
    *,
    result: Mapping[str, object],
    manifest: Mapping[str, object],
) -> JsonDict:
    """Build immutable seed-1 lineage used by the seed-2 consensus check."""
    manifest_path = str(result.get("manifest_path") or "").strip()
    metadata = _dict_at(manifest, "metadata")
    selection = _dict_at(manifest, "selection")
    binding = _dict_at(metadata, "formal_candidate_snapshot_alignment")
    promotion = _dict_at(result, "promotion_decision")
    policy_raw_compare = _dict_at(promotion, "policy_raw_compare")
    summary = _dict_at(policy_raw_compare, "compare_summary") or _dict_at(metadata, "compare_summary")
    if not manifest_path or not promotion or not policy_raw_compare:
        return {}
    identity: JsonDict = {
        "trader_type": str(result.get("trader_type") or metadata.get("trader_type") or ""),
        "as_of_date": str(metadata.get("as_of_date") or ""),
        "seed": metadata.get("seed"),
        "repeat_group_id": str(metadata.get("repeat_group_id") or ""),
        "repeat_index": metadata.get("repeat_index"),
        "repeat_total": metadata.get("repeat_total"),
        "candidate_snapshot_path": str(
            metadata.get("candidate_snapshot_path")
            or selection.get("candidate_snapshot_path")
            or binding.get("candidate_snapshot_path")
            or ""
        ),
        "candidate_snapshot_as_of_date": str(
            metadata.get("candidate_snapshot_as_of_date")
            or selection.get("candidate_snapshot_as_of_date")
            or binding.get("candidate_snapshot_as_of_date")
            or ""
        ),
        "incumbent_artifact_id": str(promotion.get("incumbent_artifact_id") or ""),
    }
    identity["selection_identity"] = build_training_selection_identity(
        meta={**metadata, "candidate_snapshot_as_of_date": identity["candidate_snapshot_as_of_date"]},
    )
    required_identity = (
        "trader_type",
        "as_of_date",
        "repeat_group_id",
        "candidate_snapshot_path",
        "candidate_snapshot_as_of_date",
        "incumbent_artifact_id",
    )
    if not all(str(identity.get(key) or "") for key in required_identity):
        return {}
    return {
        "provenance": "batch_policy_raw_repeat_result_v2",
        "run_id": str(result.get("run_id") or ""),
        "artifact_id": str(result.get("artifact_id") or ""),
        "manifest_path": manifest_path,
        "identity": identity,
        "challenger_compare_summary": summary,
        "policy_raw_compare": policy_raw_compare,
        "promotion_decision": {"policy_raw_compare": policy_raw_compare},
    }


def build_skipped_training_repeat_result_entry(
    *,
    repeat_item: Mapping[str, object],
    trader_type: str,
    repeat_search_signature: Mapping[str, object],
    reason: str,
) -> JsonDict:
    return {
        "repeat_index": _safe_int_value(repeat_item.get("repeat_index"), 0),
        "repeat_total": _safe_int_value(repeat_item.get("repeat_total"), 0),
        "seed": _safe_int_value(repeat_item.get("seed"), 0),
        "repeat_seed_offset": _safe_int_value(repeat_item.get("repeat_seed_offset"), 0),
        "repeat_seed_stride": _safe_int_value(repeat_item.get("repeat_seed_stride"), 0),
        "repeat_selection_mode": str(repeat_item.get("repeat_selection_mode") or ""),
        "repeat_group_id": str(repeat_item.get("repeat_group_id") or ""),
        "schedule_execution_context": str(repeat_item.get("schedule_execution_context") or ""),
        "search_signature": dict(repeat_search_signature),
        "status": "skipped",
        "skip_reason": str(reason),
        "result": {
            "success": False,
            "trader_type": str(trader_type),
            "status": "skipped",
            "reason": str(reason),
        },
    }


def _coerce_float(v: object) -> float | None:
    try:
        if v is None:
            return None
        return float(str(v).strip())
    except (TypeError, ValueError, OverflowError):
        return None


def _extract_compare_summary(result: Mapping[str, object] | None) -> JsonDict:
    payload = result if isinstance(result, Mapping) else {}
    metrics = _dict_at(payload, "metrics")
    compare = _dict_at(metrics, "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if challenger:
        return dict(challenger)
    promotion = _dict_at(payload, "promotion_decision")
    fallback = _dict_at(promotion, "challenger_compare_summary")
    return dict(fallback)


def _read_manifest_metadata(manifest_path: str) -> JsonDict:
    raw = str(safe_str(manifest_path))
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists() and raw.startswith("/app/"):
        path = Path(raw[len("/app/") :])
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_SCHEDULE_EXCEPTIONS:
        return {}
    if not isinstance(payload, dict):
        return {}
    meta = payload.get("metadata")
    return dict(meta) if isinstance(meta, dict) else {}


def _read_manifest_payload(manifest_path: str) -> JsonDict:
    raw = str(safe_str(manifest_path))
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists() and raw.startswith("/app/"):
        path = Path(raw[len("/app/") :])
    if not path.exists():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except READONLY_SCHEDULE_EXCEPTIONS:
        return {}
    return dict(payload) if isinstance(payload, dict) else {}


def _rehydrate_result_from_manifest(result: Mapping[str, object] | None) -> JsonDict:
    payload = dict(result) if isinstance(result, Mapping) else {}
    manifest_path = str(payload.get("manifest_path") or "")
    manifest = _read_manifest_payload(manifest_path)
    if not manifest:
        return payload
    metadata = _dict_at(manifest, "metadata")
    manifest_metrics = _dict_at(manifest, "metrics")
    if not str(payload.get("run_id") or "").strip():
        payload["run_id"] = str(manifest.get("run_id") or "")
    if not str(payload.get("trader_type") or "").strip():
        payload["trader_type"] = str(manifest.get("trader_type") or "")
    if not str(payload.get("artifact_id") or "").strip():
        artifact_node = _dict_at(manifest, "stages")
        artifact_meta = _dict_at(artifact_node, "artifact")
        payload["artifact_id"] = str(
            payload.get("artifact_id")
            or manifest.get("artifact_id")
            or artifact_meta.get("artifact_id")
            or ""
        )
    payload_metrics = _dict_at(payload, "metrics")
    metrics = dict(payload_metrics) if payload_metrics else dict(manifest_metrics)
    compare_node = _dict_at(metrics, "compare")
    if not compare_node and manifest_metrics:
        compare_node = _dict_at(manifest_metrics, "compare")
    challenger_summary = _dict_at(compare_node, "challenger_summary")
    if not challenger_summary and isinstance(metadata.get("compare_summary"), dict):
        compare_node = dict(compare_node)
        compare_node["challenger_summary"] = _dict_at(metadata, "compare_summary")
    if not isinstance(compare_node.get("promotion_decision"), dict) and isinstance(metadata.get("promotion_decision"), dict):
        compare_node = dict(compare_node)
        compare_node["promotion_decision"] = _dict_at(metadata, "promotion_decision")
    if compare_node:
        metrics["compare"] = dict(compare_node)
    payload["metrics"] = metrics
    if not isinstance(payload.get("promotion_decision"), dict) and isinstance(metadata.get("promotion_decision"), dict):
        payload["promotion_decision"] = _dict_at(metadata, "promotion_decision")
    if not isinstance(payload.get("evidence_gate"), dict):
        evidence_gate = _dict_at(manifest_metrics, "evidence_gate")
        if isinstance(evidence_gate, dict):
            payload["evidence_gate"] = dict(evidence_gate)
    if isinstance(metadata.get("policy_raw_compare"), dict):
        payload["policy_raw_compare"] = _dict_at(metadata, "policy_raw_compare")
    if isinstance(metadata.get("evaluation_alignment_review"), dict):
        payload["evaluation_alignment_review"] = _dict_at(metadata, "evaluation_alignment_review")
    if "registry_write_applied" not in payload and isinstance(metadata.get("registry_write_applied"), bool):
        payload["registry_write_applied"] = metadata["registry_write_applied"]
    if "registry_write_skip_reason" not in payload and isinstance(metadata.get("registry_write_skip_reason"), str):
        payload["registry_write_skip_reason"] = metadata["registry_write_skip_reason"]
    return payload


def build_repeat_candidate_report_from_training_result(
    *,
    trader_type: str,
    result: Mapping[str, object] | None,
    continue_source_label: str = "repeat_previous_result",
) -> JsonDict:
    payload = _rehydrate_result_from_manifest(result)
    compare_summary = _extract_compare_summary(payload)
    promotion = _dict_at(payload, "promotion_decision")
    manifest_path = str(payload.get("manifest_path") or "")
    manifest_meta = _read_manifest_metadata(manifest_path)
    return {
        "trader_type": str(normalize_trader_type(trader_type)),
        "run_id": str(payload.get("run_id") or ""),
        "artifact_id": str(payload.get("artifact_id") or ""),
        "manifest_path": str(manifest_path),
        "selection_artifact_path": str(manifest_meta.get("selection_artifact_path") or ""),
        "selection_reuse_run_id": str(manifest_meta.get("selection_reuse_run_id") or ""),
        "selection_reuse_summary_line": str(manifest_meta.get("selection_reuse_summary_line") or ""),
        "quality_gate_passed": extract_repeat_quality_gate_passed(payload),
        "evidence_gate_passed": extract_repeat_evidence_gate_passed(payload),
        "compare_score": _coerce_float(promotion.get("challenger_compare_score")),
        "continue_source_label": str(continue_source_label or "repeat_previous_result"),
        "metrics": {
            "profitability_mean": _coerce_float(compare_summary.get("profitability_mean")),
            "risk_adjusted_return_mean": _coerce_float(compare_summary.get("risk_adjusted_return_mean")),
            "max_drawdown_mean": _coerce_float(compare_summary.get("max_drawdown_mean")),
            "trade_win_rate_mean": _coerce_float(compare_summary.get("trade_win_rate_mean")),
            "turnover_cost_ratio": _coerce_float(compare_summary.get("turnover_cost_ratio")),
            "profitability_after_fee": _coerce_float(compare_summary.get("profitability_after_fee")),
        },
    }


def extract_repeat_quality_gate_passed(result: Mapping[str, object] | None) -> bool | None:
    if not isinstance(result, Mapping):
        return None
    result = _rehydrate_result_from_manifest(result)
    compare = _dict_at(_dict_at(result, "metrics"), "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if isinstance(challenger.get("quality_gate_passed"), bool):
        return bool(challenger.get("quality_gate_passed"))
    promotion = _dict_at(result, "promotion_decision")
    promotion_challenger = _dict_at(promotion, "challenger_compare_summary")
    if isinstance(promotion_challenger.get("quality_gate_passed"), bool):
        return bool(promotion_challenger.get("quality_gate_passed"))
    return None


def extract_repeat_evidence_gate_passed(result: Mapping[str, object] | None) -> bool | None:
    if not isinstance(result, Mapping):
        return None
    result = _rehydrate_result_from_manifest(result)
    evidence = _dict_at(result, "evidence_gate")
    if isinstance(evidence.get("passed"), bool):
        return bool(evidence.get("passed"))
    compare = _dict_at(_dict_at(result, "metrics"), "compare")
    challenger = _dict_at(compare, "challenger_summary")
    if isinstance(challenger.get("evidence_gate_passed"), bool):
        return bool(challenger.get("evidence_gate_passed"))
    return None


def _repeat_result_payload(item: Mapping[str, object]) -> JsonDict:
    result = _dict_at(item, "result")
    return _rehydrate_result_from_manifest(result if isinstance(result, dict) else {})


def _build_repeat_candidate_rank(
    *,
    item: Mapping[str, object],
    result: Mapping[str, object],
) -> tuple[tuple[int, int, int, float, float, float], int, str, float | None]:
    run_id = str(safe_str(result.get("run_id")))
    candidate = build_repeat_candidate_report_from_training_result(
        trader_type=str(result.get("trader_type") or ""),
        result=result,
    )
    metrics = _dict_at(candidate, "metrics")
    compare_score = candidate.get("compare_score")
    profitability_after_fee = metrics.get("profitability_after_fee")
    profitability = metrics.get("profitability_mean")
    rank = (
        1 if bool(candidate.get("artifact_id")) and bool(candidate.get("manifest_path")) else 0,
        1 if candidate.get("quality_gate_passed") is True else 0,
        1 if candidate.get("evidence_gate_passed") is True else 0,
        float(compare_score if isinstance(compare_score, (int, float)) else float("-inf")),
        float(profitability_after_fee if isinstance(profitability_after_fee, (int, float)) else float("-inf")),
        float(profitability if isinstance(profitability, (int, float)) else float("-inf")),
    )
    return (
        rank,
        _safe_int_value(item.get("repeat_index"), 0),
        str(run_id or ""),
        float(profitability_after_fee) if isinstance(profitability_after_fee, (int, float)) else None,
    )


def summarize_training_repeat_results(
    *,
    repeat_plan: Sequence[Mapping[str, object]] | None,
    repeat_results: Sequence[Mapping[str, object]] | None,
    primary_repeat_index: int = 1,
) -> JsonDict:
    plan = [item for item in list(repeat_plan or []) if isinstance(item, Mapping)]
    results = [item for item in list(repeat_results or []) if isinstance(item, Mapping)]
    planned = int(len(plan))
    completed = int(len(results))
    first_plan = plan[0] if plan else {}
    latest = results[-1] if results else {}
    primary = next(
        (
            item
            for item in results
            if _safe_int_value(item.get("repeat_index"), 0) == int(primary_repeat_index)
        ),
        (results[0] if results else {}),
    )
    success_count = 0
    quality_count = 0
    evidence_count = 0
    promoted_count = 0
    run_ids: list[str] = []
    best_repeat_index = 0
    best_repeat_run_id = ""
    best_repeat_net5: float | None = None
    best_rank: tuple[int, int, int, float, float, float] | None = None
    repeat_selection_modes: list[str] = []
    for item in results:
        result = _repeat_result_payload(item)
        if bool(result.get("success")):
            success_count += 1
        if extract_repeat_quality_gate_passed(result) is True:
            quality_count += 1
        if extract_repeat_evidence_gate_passed(result) is True:
            evidence_count += 1
        promotion = _dict_at(result, "promotion_decision")
        if (
            str(promotion.get("decision") or "") == "promote"
            and result.get("registry_write_applied") is True
        ):
            promoted_count += 1
        run_id = str(safe_str(result.get("run_id")))
        if run_id:
            run_ids.append(run_id)
        selection_mode = normalize_repeat_selection_mode(item.get("repeat_selection_mode"))
        if selection_mode not in repeat_selection_modes:
            repeat_selection_modes.append(selection_mode)
        rank, candidate_repeat_index, candidate_run_id, candidate_net5 = _build_repeat_candidate_rank(
            item=item,
            result=result,
        )
        if best_rank is None or rank >= best_rank:
            best_rank = rank
            best_repeat_index = candidate_repeat_index
            best_repeat_run_id = candidate_run_id
            best_repeat_net5 = candidate_net5
    return {
        "repeat_runs_planned": int(planned),
        "repeat_runs_completed": int(completed),
        "repeat_seed_stride": _safe_int_value(first_plan.get("repeat_seed_stride"), 0),
        "repeat_group_id": str(first_plan.get("repeat_group_id") or ""),
        "base_seed": _safe_int_value(first_plan.get("seed"), 0) if first_plan else None,
        "primary_repeat_index": _safe_int_value(
            primary.get("repeat_index"),
            1 if results else int(primary_repeat_index),
        ),
        "primary_run_id": str(_dict_at(primary, "result").get("run_id") or "") if primary else "",
        "primary_repeat_selection_mode": normalize_repeat_selection_mode(primary.get("repeat_selection_mode")),
        "latest_run_id": str(_dict_at(latest, "result").get("run_id") or "") if latest else "",
        "latest_repeat_index": _safe_int_value(latest.get("repeat_index"), 0) if latest else 0,
        "latest_repeat_selection_mode": normalize_repeat_selection_mode(latest.get("repeat_selection_mode")),
        "best_repeat_index": int(best_repeat_index),
        "best_repeat_run_id": str(best_repeat_run_id),
        "best_repeat_net5": float(best_repeat_net5) if best_repeat_net5 is not None else None,
        "repeat_selection_modes": list(repeat_selection_modes),
        "successful_runs": int(success_count),
        "quality_gate_passed_runs": int(quality_count),
        "evidence_gate_passed_runs": int(evidence_count),
        "promoted_runs": int(promoted_count),
        "run_ids": list(run_ids),
    }


def resolve_canonical_repeat_result(
    *,
    batch_node: Mapping[str, object] | None,
) -> JsonDict:
    node = batch_node if isinstance(batch_node, Mapping) else {}
    result = _dict_at(node, "result")
    repeat_summary = _dict_at(node, "repeat_summary")
    repeat_results = _list_at(node, "repeat_results")
    for item in reversed(repeat_results):
        if not isinstance(item, Mapping):
            continue
        repeat_result = _repeat_result_payload(item)
        promotion = _dict_at(repeat_result, "promotion_decision")
        if (
            promotion.get("cross_seed_confirmation_required") is True
            and promotion.get("cross_seed_promotion_final") is True
        ):
            return dict(repeat_result)
    best_repeat_run_id = str(repeat_summary.get("best_repeat_run_id") or "").strip()
    if best_repeat_run_id:
        for item in repeat_results:
            if not isinstance(item, dict):
                continue
            repeat_result = _repeat_result_payload(item)
            if str(repeat_result.get("run_id") or "").strip() == best_repeat_run_id:
                return dict(repeat_result)
    return _rehydrate_result_from_manifest(result if isinstance(result, dict) else {})


def _rank_repeat_candidate_report(node: Mapping[str, object]) -> tuple[int, int, int, float, float, float, float]:
    metrics = _dict_at(node, "metrics")
    compare_score = _coerce_float(node.get("compare_score"))
    profitability_after_fee = _coerce_float(metrics.get("profitability_after_fee"))
    profitability = _coerce_float(metrics.get("profitability_mean"))
    max_drawdown = _coerce_float(metrics.get("max_drawdown_mean"))
    return (
        1 if bool(node.get("artifact_id")) and bool(node.get("manifest_path")) else 0,
        1 if node.get("quality_gate_passed") is True else 0,
        1 if node.get("evidence_gate_passed") is True else 0,
        float(compare_score if compare_score is not None else float("-inf")),
        float(profitability_after_fee if profitability_after_fee is not None else float("-inf")),
        float(profitability if profitability is not None else float("-inf")),
        float(max_drawdown if max_drawdown is not None else float("-inf")),
    )


def _repeat_candidate_is_continue_eligible(node: Mapping[str, object]) -> bool:
    return (
        bool(node.get("artifact_id"))
        and bool(node.get("manifest_path"))
        and node.get("quality_gate_passed") is True
        and node.get("evidence_gate_passed") is True
    )


def merge_best_repeat_candidate_reports(
    *,
    current_best: Mapping[str, Mapping[str, object]],
    candidate_reports: Mapping[str, Mapping[str, object]],
    best_source_label: str = "repeat_best_so_far",
) -> dict[str, JsonDict]:
    merged: dict[str, JsonDict] = {str(k): dict(v) for k, v in current_best.items() if isinstance(v, Mapping)}
    for trader, node in candidate_reports.items():
        if not isinstance(node, dict):
            continue
        if not _repeat_candidate_is_continue_eligible(node):
            continue
        existing = merged.get(str(trader))
        if not isinstance(existing, dict) or _rank_repeat_candidate_report(node) >= _rank_repeat_candidate_report(existing):
            best_node = dict(node)
            best_node["continue_source_label"] = str(best_source_label)
            merged[str(trader)] = best_node
    return merged


def build_continue_overrides_from_candidate_reports(
    *,
    trader_reports: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> dict[str, JsonDict]:
    normalized_selection_mode = normalize_repeat_selection_mode(repeat_selection_mode)
    overrides: dict[str, JsonDict] = {}
    for trader, node in trader_reports.items():
        if not isinstance(node, dict):
            continue
        if not _repeat_candidate_is_continue_eligible(node):
            continue
        artifact_id = str(node.get("artifact_id") or "").strip()
        manifest_path = str(node.get("manifest_path") or "").strip()
        if not artifact_id or not manifest_path:
            continue
        overrides[str(trader)] = {
            "force_continue_artifact_id": str(artifact_id),
            "force_continue_manifest_path": str(manifest_path),
            "force_continue_source": str(node.get("continue_source_label") or "repeat_previous_result"),
            "repeat_selection_mode": str(normalized_selection_mode),
        }
        if normalized_selection_mode == "same_pool":
            selection_artifact_path = str(node.get("selection_artifact_path") or "").strip()
            selection_reuse_run_id = str(node.get("selection_reuse_run_id") or "").strip()
            if not selection_reuse_run_id:
                selection_reuse_run_id = str(node.get("run_id") or "").strip()
            if selection_artifact_path:
                overrides[str(trader)]["selection_artifact_path"] = str(selection_artifact_path)
            if selection_reuse_run_id:
                overrides[str(trader)]["selection_reuse_run_id"] = str(selection_reuse_run_id)
            overrides[str(trader)]["selection_reuse_required"] = True
    return overrides


def build_repeat_selection_reuse_overrides_from_candidate_reports(
    *,
    trader_reports: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> dict[str, JsonDict]:
    """Return only the immutable selection identity needed by a paired repeat.

    A formal repeat validates seed stability.  It may reuse the first run's
    selection artifact, but must never inherit that run's challenger weights.
    Selection availability is intentionally independent of quality/promotion
    gates: a poor candidate is still a valid fixed pool for the paired run.
    """
    if normalize_repeat_selection_mode(repeat_selection_mode) != "same_pool":
        return {}

    overrides: dict[str, JsonDict] = {}
    for trader, node in trader_reports.items():
        if not isinstance(node, Mapping):
            continue
        selection_artifact_path = str(node.get("selection_artifact_path") or "").strip()
        selection_reuse_run_id = str(node.get("selection_reuse_run_id") or "").strip()
        if not selection_reuse_run_id:
            # The first repeat owns the fixed-pool artifact. Preserve that run as
            # the immutable selection lineage for the independent-seed repeat.
            selection_reuse_run_id = str(node.get("run_id") or "").strip()
        if not selection_artifact_path and not selection_reuse_run_id:
            continue
        override: JsonDict = {
            "repeat_selection_mode": "same_pool",
            "selection_reuse_required": True,
        }
        if selection_artifact_path:
            override["selection_artifact_path"] = selection_artifact_path
        if selection_reuse_run_id:
            override["selection_reuse_run_id"] = selection_reuse_run_id
        overrides[str(trader)] = override
    return overrides


def build_repeat_search_signature(
    *,
    repeat_seed: int,
    continue_overrides: Mapping[str, Mapping[str, object]],
    repeat_selection_mode: str | None = None,
) -> JsonDict:
    artifact_map = {
        str(trader): str((node or {}).get("force_continue_artifact_id") or "")
        for trader, node in sorted((continue_overrides or {}).items())
        if str((node or {}).get("force_continue_artifact_id") or "")
    }
    selection_reuse_map = {
        str(trader): str((node or {}).get("selection_reuse_run_id") or "")
        for trader, node in sorted((continue_overrides or {}).items())
        if str((node or {}).get("selection_reuse_run_id") or "")
    }
    signature_core = {
        "repeat_seed": int(repeat_seed),
        "repeat_selection_mode": normalize_repeat_selection_mode(repeat_selection_mode),
        "continue_override_artifacts": dict(artifact_map),
        "selection_reuse_run_ids": dict(selection_reuse_map),
    }
    signature_key = json.dumps(signature_core, ensure_ascii=False, sort_keys=True)
    return {
        "repeat_seed": int(repeat_seed),
        "repeat_selection_mode": normalize_repeat_selection_mode(repeat_selection_mode),
        "continue_override_artifacts": dict(artifact_map),
        "selection_reuse_run_ids": dict(selection_reuse_map),
        "signature_key": str(signature_key),
    }


def build_repeat_search_reuse_diagnostics(
    *,
    repeat_reports: Sequence[Mapping[str, object]],
) -> JsonDict:
    if not repeat_reports:
        return {
            "duplicate_signature_count": 0,
            "duplicate_signatures": [],
            "same_seed_repeat_groups": {},
            "status": "ok",
            "summary_line": "当前没有 repeat 级搜索签名可分析。",
        }
    seen: dict[str, int] = {}
    duplicate_signatures: JsonRows = []
    same_seed_groups: dict[str, list[int]] = {}
    for node in repeat_reports:
        signature = _dict_at(node, "search_signature")
        repeat_index = _safe_int_value(node.get("repeat_index"), 0)
        repeat_seed = _safe_int_value(signature.get("repeat_seed") or node.get("seed"), 0)
        same_seed_groups.setdefault(str(repeat_seed), []).append(repeat_index)
        signature_key = str(signature.get("signature_key") or "")
        if not signature_key:
            continue
        previous = seen.get(signature_key)
        if previous is not None:
            duplicate_signatures.append(
                {
                    "signature_key": str(signature_key),
                    "first_seen_repeat_index": int(previous),
                    "repeated_repeat_index": int(repeat_index),
                    "repeat_seed": int(repeat_seed),
                    "continue_override_artifacts": _dict_at(signature, "continue_override_artifacts"),
                }
            )
        else:
            seen[signature_key] = repeat_index
    repeated_seed_groups = {
        seed: repeats
        for seed, repeats in same_seed_groups.items()
        if len(repeats) > 1
    }
    status = "warning" if duplicate_signatures else "ok"
    if duplicate_signatures:
        summary_line = (
            f"检测到 {len(duplicate_signatures)} 组重复搜索签名；"
            "人话：至少有若干 repeat 在同 seed + 同续训起点下重复搜索，需警惕结果机械重复。"
        )
    elif repeated_seed_groups:
        summary_line = (
            "存在重复 seed，但续训起点不完全相同；"
            "人话：这不一定有问题，但后续分析时要确认是否真的走出了新轨迹。"
        )
    else:
        summary_line = "本轮 repeats 的 seed/续训起点组合未见重复搜索签名。"
    return {
        "duplicate_signature_count": int(len(duplicate_signatures)),
        "duplicate_signatures": list(duplicate_signatures),
        "same_seed_repeat_groups": dict(repeated_seed_groups),
        "status": status,
        "summary_line": summary_line,
    }


def _schedule_mapping(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _parse_iso_date(raw: object) -> date | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def _resolve_recent_fair25d_freshness_status(
    challenger_summary: Mapping[str, object],
) -> tuple[str, str]:
    """Check frozen fact bindings without replacing the persisted qualification."""
    if "policy_raw_fairness_qualification" in challenger_summary:
        qualification = resolve_policy_raw_qualification_facts(challenger_summary)
        if qualification.get("can_be_used_for_model_promotion") is not True:
            return "unavailable", str(qualification.get("reason") or "policy_raw_qualification_not_ready")
    facts = _dict_at(challenger_summary, "promotion_metric_scope_facts")
    if not facts:
        facts = _dict_at(_dict_at(challenger_summary, "compare_summary"), "promotion_metric_scope_facts")
    if str(facts.get("freshness_status") or "").strip().lower() != "ok":
        return "unavailable", "recent_fair25d_freshness_status_missing"
    if (
        str(facts.get("preflight_status") or "").strip().lower() != "success"
        or str(facts.get("freshness_source") or "").strip()
        != "recent_fair25d_preflight.latest_complete_trade_date"
    ):
        return "unavailable", "recent_fair25d_preflight_source_invalid"
    latest_text = str(
        facts.get("latest_mature_trading_day")
        or facts.get("latest_completed_trading_day")
        or ""
    ).strip()
    window_end = str(facts.get("evaluation_end") or facts.get("compare_window_end") or "").strip()
    window_start = str(facts.get("evaluation_window_start") or "").strip()
    training_as_of = str(facts.get("training_as_of_date") or "").strip()
    compare_summary = _dict_at(challenger_summary, "compare_summary")
    summary_window_start = str(
        challenger_summary.get("window_start")
        or challenger_summary.get("compare_window_start")
        or compare_summary.get("window_start")
        or compare_summary.get("compare_window_start")
        or ""
    ).strip()
    summary_window_end = str(
        challenger_summary.get("window_end")
        or challenger_summary.get("compare_window_end")
        or compare_summary.get("window_end")
        or compare_summary.get("compare_window_end")
        or ""
    ).strip()
    lag = facts.get("trading_day_lag")
    max_lag = facts.get("max_trading_day_lag", 3)
    if type(lag) is not int or type(max_lag) is not int:
        return "unavailable", "recent_fair25d_trading_day_lag_missing"
    latest_date = _parse_iso_date(latest_text)
    end_date = _parse_iso_date(window_end)
    start_date = _parse_iso_date(window_start)
    training_date = _parse_iso_date(training_as_of)
    if (
        latest_date is None
        or end_date is None
        or start_date is None
        or training_date is None
        or end_date > latest_date
        or start_date >= end_date
        or not summary_window_end
        or summary_window_end != window_end
        or not summary_window_start
        or summary_window_start != window_start
    ):
        return "unavailable", "recent_fair25d_freshness_dates_invalid"
    temporal_status = str(facts.get("temporal_status") or "").strip().lower()
    expected_temporal_status = (
        "research_current_overlap" if start_date <= training_date else "ok"
    )
    if temporal_status and temporal_status != expected_temporal_status:
        return "unavailable", "recent_fair25d_temporal_status_mismatch"
    if expected_temporal_status == "research_current_overlap" and not temporal_status:
        return "unavailable", "recent_fair25d_temporal_status_missing"
    raw_calendar = facts.get("calendar_trading_days")
    calendar_days: list[str] = []
    if isinstance(raw_calendar, list):
        for value in raw_calendar:
            parsed = _parse_iso_date(value)
            if parsed is None or parsed.isoformat() != str(value):
                return "unavailable", "recent_fair25d_calendar_dates_invalid"
            calendar_days.append(parsed.isoformat())
    if (
        max_lag != 3
        or lag < 0
        or lag > max_lag
        or not calendar_days
        or calendar_days != sorted(set(calendar_days))
        or calendar_days[0] != window_end
        or calendar_days[-1] != latest_text
        or len(calendar_days) - 1 != lag
        or temporal_status not in {"", "ok", "research_current_overlap"}
    ):
        return "stale", "recent_fair25d_window_older_than_three_trading_days"
    if str(facts.get("selection_policy") or "").strip().lower() != "pre_registered_single_candidate":
        return "unavailable", "recent_fair25d_selection_policy_missing"
    return "ok", "recent_fair25d_fresh_and_pre_registered"


def _resolve_formal_temporal_oos_status(
    challenger_summary: Mapping[str, object],
    *,
    training_as_of_date: object,
    policy_raw_compare: Mapping[str, object],
    strict_recent_identity: bool = False,
) -> str:
    """Return the persisted temporal qualification for a formal challenger.

    The qualification was nested differently across completed sidecar payloads.
    Keep this read-only compatibility adapter here so the registry gate does not
    infer temporal safety from a generic ``status=ready`` field.
    """
    candidates: list[JsonDict] = []
    invalid_seen = False
    strict_recent = bool(strict_recent_identity)
    raw_summary = _schedule_mapping(policy_raw_compare.get("compare_summary"))
    canonical = resolve_policy_raw_qualification_facts(policy_raw_compare)
    if str(canonical.get("qualification_source") or "") == "policy_raw_compare":
        if canonical.get("can_be_used_for_model_promotion") is not True:
            return ""
        temporal = _schedule_mapping(canonical.get("temporal_oos_qualification"))
        incumbent = _schedule_mapping(canonical.get("incumbent_fairness_window_qualification"))
        expected_training = _parse_iso_date(training_as_of_date)
        expected_start = _parse_iso_date(policy_raw_compare.get("compare_window_start"))
        expected_end = _parse_iso_date(policy_raw_compare.get("compare_window_end"))
        status = str(temporal.get("status") or canonical.get("temporal_oos_status") or "").strip().lower()
        if expected_training is None or expected_start is None or expected_end is None or not status:
            return ""
        if status == "research_current_overlap":
            training_cutoff = _parse_iso_date(temporal.get("challenger_training_as_of_date"))
            compare_start = _parse_iso_date(temporal.get("compare_window_start"))
            compare_end = _parse_iso_date(temporal.get("compare_window_end"))
            if strict_recent and (
                training_cutoff != expected_training
                or compare_start != expected_start
                or compare_end != expected_end
                or compare_start is None
                or compare_end is None
                or compare_start > training_cutoff
                or compare_end < compare_start
            ):
                return ""
            return "research_current_overlap"
        if status != "ok":
            return ""
        training_cutoff = _parse_iso_date(temporal.get("challenger_training_as_of_date"))
        compare_start = _parse_iso_date(temporal.get("compare_window_start"))
        compare_end = _parse_iso_date(temporal.get("compare_window_end"))
        if not (
            training_cutoff == expected_training
            and compare_start == expected_start
            and compare_end == expected_end
            and compare_start is not None
            and compare_end is not None
            and compare_end >= compare_start > training_cutoff
            and temporal.get("can_be_used_for_replace_decision") is True
        ):
            return ""
        if incumbent and incumbent.get("can_be_used_for_replace_decision") is not True:
            return ""
        return "ok"
    for summary in (challenger_summary, raw_summary):
        formal_reference = _schedule_mapping(summary.get("formal_reference_eval"))
        execution_evidence = _schedule_mapping(summary.get("policy_raw_execution_evidence"))
        if raw_summary and summary is challenger_summary and str(
            formal_reference.get("evaluation_target_source") or summary.get("evaluation_target_source") or ""
        ) != "policy_raw_seat_local":
            # Formal/downstream diagnostics do not qualify or veto RAW OOS.
            formal_reference = {}
        for parent in (formal_reference, execution_evidence, summary):
            fairness = _schedule_mapping(parent.get("fairness_window_qualification"))
            temporal_claim = _schedule_mapping(fairness.get("temporal_oos_qualification"))
            if (
                "fairness_window_qualification" in parent
                and fairness.get("can_be_used_for_replace_decision") is not True
                and str(temporal_claim.get("status") or fairness.get("temporal_oos_status") or "")
                .strip()
                .lower()
                != "research_current_overlap"
            ):
                invalid_seen = True
            direct = _schedule_mapping(parent.get("temporal_oos_qualification"))
            if direct:
                candidates.append(direct)
            nested = _schedule_mapping(fairness.get("temporal_oos_qualification"))
            if nested:
                candidates.append(nested)
            elif fairness.get("temporal_oos_status"):
                candidates.append(fairness)

    incumbent = _schedule_mapping(policy_raw_compare.get("incumbent_compare_candidate"))
    incumbent_summary = _schedule_mapping(incumbent.get("summary"))
    for parent in (
        _schedule_mapping(policy_raw_compare.get("incumbent_policy_raw_execution_evidence")),
        _schedule_mapping(incumbent_summary.get("policy_raw_execution_evidence")),
    ):
        if "fairness_window_qualification" in parent and _schedule_mapping(
            parent.get("fairness_window_qualification")
        ).get("can_be_used_for_replace_decision") is not True:
            invalid_seen = True

    expected_training = _parse_iso_date(training_as_of_date)
    expected_start = _parse_iso_date(policy_raw_compare.get("compare_window_start"))
    expected_end = _parse_iso_date(policy_raw_compare.get("compare_window_end"))
    if expected_training is None or expected_start is None or expected_end is None or not candidates:
        return ""
    overlap_seen = False
    for candidate in candidates:
        status = str(
            candidate.get("status") or candidate.get("temporal_oos_status") or ""
        ).strip().lower()
        if status == "research_current_overlap":
            training_cutoff = _parse_iso_date(candidate.get("challenger_training_as_of_date"))
            compare_start = _parse_iso_date(candidate.get("compare_window_start"))
            compare_end = _parse_iso_date(candidate.get("compare_window_end"))
            if strict_recent and (
                training_cutoff != expected_training
                or compare_start != expected_start
                or compare_end != expected_end
                or compare_start is None
                or compare_end is None
                or compare_start > training_cutoff
                or compare_end < compare_start
            ):
                invalid_seen = True
                continue
            overlap_seen = True
            continue
        if status != "ok":
            invalid_seen = True
            continue
        # A generic status is not temporal evidence.  For formal OOS, the
        # persisted qualification must carry the dates and its own positive
        # replacement assertion; otherwise a copied/flattened diagnostic can
        # accidentally authorize registry writes.
        training_cutoff = _parse_iso_date(candidate.get("challenger_training_as_of_date"))
        compare_start = _parse_iso_date(candidate.get("compare_window_start"))
        compare_end = _parse_iso_date(candidate.get("compare_window_end"))
        if (
            training_cutoff == expected_training
            and compare_start == expected_start
            and compare_end == expected_end
            and compare_start is not None
            and compare_end is not None
            and training_cutoff is not None
            and compare_end >= compare_start > training_cutoff
            and candidate.get("can_be_used_for_replace_decision") is True
        ):
            continue
        invalid_seen = True
    # ``temporal_overlap_diagnostic`` is deliberately not read here.  It is a
    # derived diagnostic field and can never establish post-training OOS.
    if invalid_seen and strict_recent:
        return ""
    if overlap_seen:
        return "research_current_overlap"
    return "ok"


def _apply_temporal_oos_qualification(
    *,
    fairness_window_qualification: Mapping[str, object] | None,
    challenger_training_as_of_date: str,
    compare_window_start: str,
    compare_window_end: str,
    sector_calibration_status: str = "",
) -> JsonDict:
    out = dict(fairness_window_qualification or {})
    training_as_of_text = str(challenger_training_as_of_date or "").strip()
    window_start_text = str(compare_window_start or "").strip()
    window_end_text = str(compare_window_end or "").strip()
    temporal: JsonDict = {
        "status": "missing_temporal_oos_evidence",
        "reason": "missing_or_invalid_temporal_oos_dates",
        "challenger_training_as_of_date": training_as_of_text,
        "compare_window_start": window_start_text,
        "compare_window_end": window_end_text,
        "facts_only": True,
    }
    try:
        training_as_of = date.fromisoformat(training_as_of_text)
        window_start = date.fromisoformat(window_start_text)
        window_end = date.fromisoformat(window_end_text)
        if window_end < window_start:
            raise ValueError("compare_window_end_before_start")
    except ValueError:
        pass
    else:
        if window_start > training_as_of:
            temporal.update(
                {
                    "status": "ok",
                    "reason": "strict_post_training_window",
                    "can_be_used_for_replace_decision": True,
                }
            )
        else:
            temporal.update(
                {
                    "status": "research_current_overlap",
                    "reason": "compare_window_overlaps_challenger_training_data",
                    "can_be_used_for_replace_decision": False,
                }
            )
    if sector_calibration_status and sector_calibration_status not in {"ok", "unused", "legacy_unproven"}:
        temporal.update({"status": "unavailable", "reason": f"sector_calibration_{sector_calibration_status}", "can_be_used_for_replace_decision": False})
    out["temporal_oos_status"] = str(temporal["status"])
    out["temporal_oos_qualification"] = temporal
    if not bool(out.get("required_for_replace_decision")):
        return out
    if str(temporal.get("status") or "") == "ok":
        return out
    out["status"] = str(temporal["status"])
    out["can_be_used_for_replace_decision"] = False
    out["reason"] = str(temporal["reason"])
    return out


def _challenger_coverage_allows_recent_pair(fairness: Mapping[str, object]) -> bool:
    if fairness.get("legacy_read_only") is True:
        return False
    if fairness.get("can_be_used_for_replace_decision") is True:
        return True
    temporal = _dict_at(fairness, "temporal_oos_qualification")
    selector = _dict_at(fairness, "selector_temporal_identity")
    expected = fairness.get("expected_trading_days")
    return bool(
        fairness.get("facts_source") == "replay_window_coverage_facts"
        and fairness.get("required_for_replace_decision") is True
        and fairness.get("can_be_used_for_replace_decision") is False
        and fairness.get("status") == "research_current_overlap"
        and temporal.get("status") == "research_current_overlap"
        and selector.get("historical_override_only") is not True
        and type(expected) is int
        and expected > 0
        and type(fairness.get("complete_trading_days")) is int
        and fairness.get("complete_trading_days") == expected
        and type(fairness.get("missing_days_union_count")) is int
        and fairness.get("missing_days_union_count") == 0
    )


def build_policy_raw_qualification_facts(
    *,
    challenger_fairness: Mapping[str, object] | None,
    incumbent_fairness: Mapping[str, object] | None,
    promotion_metric_scope: str,
    recent_fair25d_status: str,
    recent_fair25d_reason: str,
) -> JsonDict:
    """Produce the single current policy-RAW qualification fact.

    Nested fairness nodes remain in old scorecards for historical reading, but
    new compare results publish this top-level object once. Promotion readers
    must use this object rather than selecting among copied nested summaries.
    """
    challenger = dict(challenger_fairness) if isinstance(challenger_fairness, Mapping) else {}
    incumbent = dict(incumbent_fairness) if isinstance(incumbent_fairness, Mapping) else {}
    temporal = _dict_at(challenger, "temporal_oos_qualification")
    scope = str(promotion_metric_scope or "unavailable").strip().lower() or "unavailable"
    recent_status = str(recent_fair25d_status or "unavailable").strip().lower() or "unavailable"
    temporal_status = str(
        temporal.get("status") or challenger.get("temporal_oos_status") or ""
    ).strip().lower()
    eligible = bool(
        scope == "recent_fair25d"
        and recent_status == "ok"
        and _challenger_coverage_allows_recent_pair(challenger)
        and incumbent.get("can_be_used_for_replace_decision") is True
    )
    return {
        "status": "ok" if eligible else "unavailable",
        "reason": (
            "policy_raw_recent_fair25d_qualification_ready"
            if eligible
            else str(recent_fair25d_reason or challenger.get("reason") or "policy_raw_qualification_not_ready")
        ),
        "can_be_used_for_model_promotion": bool(eligible),
        "can_be_used_for_replace_decision": bool(eligible),
        "promotion_metric_scope": scope,
        "recent_fair25d_status": recent_status,
        "recent_fair25d_reason": str(recent_fair25d_reason or ""),
        "temporal_oos_status": str(temporal_status or "missing"),
        "temporal_oos_qualification": dict(temporal),
        "challenger_fairness_window_qualification": challenger,
        "incumbent_fairness_window_qualification": incumbent,
        "facts_only": True,
    }


def resolve_policy_raw_qualification_facts(
    compare: Mapping[str, object] | None,
) -> JsonDict:
    """Read the one current qualification node, with one legacy fallback.

    The fallback is intentionally narrow and read-only. It supports old
    sidecars while preventing a current gate from merging conflicting copies
    from formal-reference, summary, and diagnostic branches.
    """
    node = dict(compare or {})
    if "policy_raw_fairness_qualification" in node:
        canonical = node.get("policy_raw_fairness_qualification")
        invalid: JsonDict = {
            "status": "unavailable",
            "reason": "policy_raw_qualification_invalid",
            "can_be_used_for_model_promotion": False,
            "can_be_used_for_replace_decision": False,
            "qualification_source": "policy_raw_compare",
            "facts_only": True,
        }
        if not isinstance(canonical, Mapping) or not canonical:
            return invalid
        current = {**dict(canonical), "qualification_source": "policy_raw_compare"}
        if (
            canonical.get("status") not in ("ok", "unavailable")
            or type(canonical.get("can_be_used_for_model_promotion")) is not bool
            or type(canonical.get("can_be_used_for_replace_decision")) is not bool
        ):
            return invalid
        if (
            canonical.get("status") != "ok"
            or canonical.get("can_be_used_for_model_promotion") is not True
            or canonical.get("can_be_used_for_replace_decision") is not True
        ):
            return {
                **current,
                "status": "unavailable",
                "can_be_used_for_model_promotion": False,
                "can_be_used_for_replace_decision": False,
            }
        if (
            canonical.get("promotion_metric_scope") != "recent_fair25d"
            or canonical.get("recent_fair25d_status") != "ok"
            or not isinstance(canonical.get("temporal_oos_qualification"), Mapping)
            or not isinstance(canonical.get("challenger_fairness_window_qualification"), Mapping)
            or not isinstance(canonical.get("incumbent_fairness_window_qualification"), Mapping)
        ):
            return invalid
        challenger_fairness = canonical.get("challenger_fairness_window_qualification")
        incumbent_fairness = canonical.get("incumbent_fairness_window_qualification")
        if (
            not isinstance(challenger_fairness, Mapping)
            or not isinstance(incumbent_fairness, Mapping)
            or not _challenger_coverage_allows_recent_pair(challenger_fairness)
            or incumbent_fairness.get("can_be_used_for_replace_decision") is not True
        ):
            return invalid
        return current
    summary = _dict_at(node, "compare_summary")
    evidence = _dict_at(summary, "policy_raw_execution_evidence")
    legacy = evidence.get("fairness_window_qualification")
    if isinstance(legacy, Mapping):
        return {
            **dict(legacy),
            "can_be_used_for_model_promotion": False,
            "can_be_used_for_replace_decision": False,
            "qualification_source": "legacy_policy_raw_execution_evidence",
            "legacy_read_only": True,
        }
    return {
        "status": "unavailable",
        "reason": "policy_raw_qualification_missing",
        "qualification_source": "missing",
        "facts_only": True,
    }


def _resolve_sector_calibration_temporal_status(
    *, metadata: Mapping[str, object], training_as_of_date: str,
) -> str:
    """Check persisted fit dates without reading files or changing research."""
    features = _schedule_mapping(metadata.get("sector_features"))
    node = _schedule_mapping(features.get("calibration"))
    switches = {**metadata, **_schedule_mapping(metadata.get("observation_profile_effective_switches")),
                **_schedule_mapping(metadata.get("observation_contract"))}
    if switches.get("enable_sector_features") is False or switches.get("enable_sector_raw_facts") is True:
        return "unused"
    if "binding_version" not in node:
        return "legacy_unproven"
    from share.contracts.model_version_contracts import RL_SECTOR_CALIBRATION_BINDING_VERSION

    if node.get("binding_version") != RL_SECTOR_CALIBRATION_BINDING_VERSION:
        return "unavailable"
    values = _schedule_mapping(node.get("calibration"))
    if not node.get("model_version_id") and not node.get("artifact_path") and node.get("ready") is False:
        return "ok" if values == {"heat_strength_high": 0.2, "heat_strength_low": -0.2} else "unavailable"
    cutoff = _parse_iso_date(training_as_of_date)
    fitted_end = _parse_iso_date(node.get("data_end_date"))
    fitted_start = _parse_iso_date(node.get("data_start_date"))
    if not node.get("model_version_id") or not node.get("artifact_path") or cutoff is None or fitted_end is None or fitted_start is None or fitted_end < fitted_start:
        return "unavailable"
    return "ok" if fitted_end <= cutoff else "fit_after_training_cutoff"
