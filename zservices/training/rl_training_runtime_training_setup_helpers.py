"""
文件路径：zservices/training/rl_training_runtime_training_setup_helpers.py
文件名：rl_training_runtime_training_setup_helpers.py
文件职责：承接 rl_training_runtime 中 selection 后的训练前置上下文拼装逻辑。
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextlib import contextmanager
from copy import deepcopy
from datetime import date, timedelta
from pathlib import Path
from typing import Literal, Protocol, SupportsFloat, SupportsIndex, SupportsInt, TypedDict

import pandas as pd

from share.contracts.model_version_contracts import RL_TRAINING_STEP_TIMING_SEMANTICS
from zservices.data.trad_data_snapshot_runtime import hold_unified_snapshot_read_lease
from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot
from zservices.training.rl_training_runtime_tradability_helpers import (
    FrozenTrainingTradabilitySnapshot,
    build_training_tradability_identity,
    build_training_tradability_snapshots,
    validate_training_tradability_identity,
)

JsonDict = dict[str, object]
ReplayServingProfile = tuple[Mapping[str, object], Mapping[str, bool]]

_PREPARED_FRAME_DIGEST_CONTRACT_VERSION = "pandas_hash_pandas_object_le_u64_active_basket_warmup_v2"


@contextmanager
def hold_training_snapshot_read_lease() -> Iterator[None]:
    """Keep unified and external calibration inputs stable through a run."""
    with freeze_sector_env_calibration_snapshot():
        if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() == "research_iofast":
            with hold_unified_snapshot_read_lease(purpose="rl_training_runtime"):
                yield
        else:
            yield


def read_policy_raw_snapshot_input_receipt(*, start_date: str, end_date: str) -> JsonDict:
    """Read the current evaluation snapshot identity while holding a reader lease."""
    from config.path_manager import get_path_manager
    from zservices.data.trad_data_snapshot_runtime import (
        SNAPSHOT_GENERATION_MARKER_NAME,
        SnapshotInputFileRequirement,
        build_snapshot_input_receipt,
        has_snapshot_daily_market_files,
    )

    root = Path(get_path_manager().get_data_dir())
    marker = json.loads((root / SNAPSHOT_GENERATION_MARKER_NAME).read_text(encoding="utf-8"))
    if not isinstance(marker, dict) or not isinstance(marker.get("generation_id"), str) or not marker["generation_id"].strip():
        raise ValueError("policy_raw_snapshot_generation_missing")
    coverage = marker.get("required_end_ymd")
    if not isinstance(coverage, str) or len(coverage) != 8:
        raise ValueError("policy_raw_snapshot_generation_coverage_invalid")
    coverage_day = date.fromisoformat(coverage)
    if coverage_day.strftime("%Y%m%d") != coverage:
        raise ValueError("policy_raw_snapshot_generation_coverage_invalid")
    if coverage_day < date.fromisoformat(end_date) or not has_snapshot_daily_market_files(
        unified_root=root, trade_date=end_date,
    ):
        raise ValueError("policy_raw_snapshot_generation_coverage_missing")
    receipt = build_snapshot_input_receipt(
        unified_root=root,
        requirements=[SnapshotInputFileRequirement(
            family="snapshot_generation", relative_path=SNAPSHOT_GENERATION_MARKER_NAME,
            expected_json_values=(("schema_version", "trad_data_snapshot_generation_v1"), ("status", "ready")),
        )],
        coverage_start_date=start_date,
        coverage_end_date=end_date,
    )
    if receipt.get("status") != "ready":
        raise ValueError("policy_raw_snapshot_generation_not_ready")
    return receipt


def bind_policy_raw_snapshot_input_receipt(*, request_path: Path, request_payload: JsonDict) -> JsonDict:
    """Bind a sidecar's first snapshot generation; never adopt old replay output."""
    from zinfra.utils.atomic_file_writer import AtomicFileWriter

    field = "evaluation_snapshot_input_receipt"
    if str(os.environ.get("SCHEDULER_EXECUTION_LANE") or "").strip() != "research_iofast":
        if field in request_payload:
            raise ValueError("policy_raw_snapshot_receipt_requires_iofast")
        return {}
    receipt = read_policy_raw_snapshot_input_receipt(
        start_date=str(request_payload.get("start_date") or ""),
        end_date=str(request_payload.get("end_date") or ""),
    )
    if field in request_payload:
        if request_payload[field] != receipt:
            raise ValueError("policy_raw_snapshot_generation_changed_recheck_required")
        return receipt
    for key in ("generated_plan_root_base", "incumbent_generated_plan_root_base",
                "trajectory_output_dir", "incumbent_trajectory_output_dir"):
        value = request_payload.get(key)
        if isinstance(value, str) and value and Path(value).exists() and any(Path(value).iterdir()):
            raise ValueError("policy_raw_legacy_outputs_without_snapshot_receipt")
    updated = {**request_payload, field: receipt}
    AtomicFileWriter.write_text(request_path, json.dumps(updated, ensure_ascii=False, indent=2) + "\n", backup=False)
    request_payload[field] = receipt
    return receipt


def resolve_policy_raw_sidecar_snapshot_receipt(
    *, request_path: Path, prior: Mapping[str, object] | None, evaluation_days: Iterable[str],
) -> JsonDict:
    """Preserve an existing binding or inherit seed 1, before rewriting a request."""
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_snapshot_input_digest

    field = "evaluation_snapshot_input_receipt"
    existing = json.loads(request_path.read_text(encoding="utf-8")) if request_path.exists() else {}
    if not isinstance(existing, dict):
        raise ValueError("policy_raw_existing_request_invalid")
    if field not in existing:
        paths = [request_path.parent / folder / lane for folder in ("generated_plans", "trajectories")
                 for lane in ("challenger", "incumbent")]
        paths.extend(Path(value) for key in ("generated_plan_root_base", "incumbent_generated_plan_root_base",
                     "trajectory_output_dir", "incumbent_trajectory_output_dir")
                     if isinstance(value := existing.get(key), str) and value)
        if any(path.exists() and any(path.iterdir()) for path in paths):
            raise ValueError("policy_raw_legacy_outputs_without_snapshot_receipt")
    days = list(evaluation_days)
    receipt = existing.get(field)
    if prior is not None:
        compare = _dict_or_empty(prior.get("policy_raw_compare"))
        if not resolve_policy_raw_snapshot_input_digest(compare):
            raise ValueError("policy_raw_prior_snapshot_input_receipt_invalid")
        prior_receipt = compare.get(field)
        if field in existing and receipt != prior_receipt:
            raise ValueError("policy_raw_existing_snapshot_input_receipt_mismatch")
        receipt = prior_receipt
    if receipt is None and field not in existing:
        return {}
    candidate = {field: receipt, "compare_window_start": days[0] if days else "",
                 "compare_window_end": days[-1] if days else ""}
    if not resolve_policy_raw_snapshot_input_digest(candidate):
        raise ValueError("policy_raw_snapshot_input_receipt_window_invalid")
    return _dict_or_empty(receipt)


def resolve_policy_raw_sidecar_lane_identity(
    *, request_path: Path, prior: Mapping[str, object] | None,
    field: Literal["bound_market_env", "sector_calibration"] = "bound_market_env",
) -> JsonDict:
    """Keep the evaluation group's original lane bindings when rebuilding a request."""
    from zservices.training.rl_training_runtime_schedule import (
        resolve_policy_raw_bound_market_env_digest,
        resolve_policy_raw_sector_calibration_digest,
    )

    validate = resolve_policy_raw_sector_calibration_digest if field == "sector_calibration" else resolve_policy_raw_bound_market_env_digest
    existing = json.loads(request_path.read_text(encoding="utf-8")) if request_path.exists() else {}
    if not isinstance(existing, dict):
        raise ValueError("policy_raw_existing_request_invalid")
    if field not in existing:
        paths = [request_path.parent / folder / lane for folder in ("generated_plans", "trajectories")
                 for lane in ("challenger", "incumbent")]
        paths.extend(Path(value) for key in ("generated_plan_root_base", "incumbent_generated_plan_root_base",
                     "trajectory_output_dir", "incumbent_trajectory_output_dir")
                     if isinstance(value := existing.get(key), str) and value)
        if any(path.is_dir() and any(path.iterdir()) for path in paths):
            raise ValueError(f"policy_raw_legacy_outputs_without_{field}_identity")
    binding = _dict_or_empty(existing.get(field))
    if field in existing and not validate(existing):
        raise ValueError(f"policy_raw_existing_{field}_identity_invalid")
    if prior is not None:
        compare = _dict_or_empty(prior.get("policy_raw_compare"))
        if not validate(compare):
            raise ValueError(f"policy_raw_prior_{field}_identity_invalid")
        inherited = _dict_or_empty(compare.get(field))
        if field in existing and binding != inherited:
            raise ValueError(f"policy_raw_existing_{field}_identity_mismatch")
        binding = inherited
    return deepcopy(binding)


def bind_policy_raw_lane_identity(
    *, request_path: Path, request_payload: JsonDict, identities: Mapping[str, object],
    field: Literal["bound_market_env", "sector_calibration"] = "bound_market_env",
) -> JsonDict:
    """Bind actual observation inputs before either replay lane can execute."""
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zinfra.utils.process_lock import acquire_process_lock
    from zservices.training.rl_training_runtime_schedule import (
        resolve_policy_raw_bound_market_env_digest,
        resolve_policy_raw_sector_calibration_digest,
    )

    validate = resolve_policy_raw_sector_calibration_digest if field == "sector_calibration" else resolve_policy_raw_bound_market_env_digest
    binding = deepcopy(dict(identities))
    if not validate({**request_payload, field: binding}):
        raise ValueError(f"policy_raw_{field}_identity_invalid")
    lock = acquire_process_lock(path=str(request_path.with_suffix(".risk.lock")))
    try:
        expected = resolve_policy_raw_sidecar_lane_identity(request_path=request_path, prior=None, field=field)
        if expected and expected != binding:
            raise ValueError(f"policy_raw_{field}_identity_mismatch")
        current = json.loads(request_path.read_text(encoding="utf-8"))
        if not isinstance(current, dict):
            raise ValueError("policy_raw_existing_request_invalid")
        if field not in current:
            current[field] = binding
            AtomicFileWriter.write_text(request_path, json.dumps(current, ensure_ascii=False, indent=2), backup=False)
        request_payload[field] = deepcopy(binding)
        return binding
    finally:
        lock.release()


def resolve_policy_raw_sidecar_cost_model_snapshot(
    *, request_path: Path, prior: Mapping[str, object] | None, frozen: Mapping[str, object] | None = None,
) -> JsonDict:
    """Use the start or existing cost snapshot, or inherit verified seed-1 costs."""
    from zservices.trading.replay.index_service import resolve_replay_cost_model_snapshot
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_execution_condition_digest

    field = "evaluation_cost_model_snapshot"
    existing = json.loads(request_path.read_text(encoding="utf-8")) if request_path.exists() else {}
    if not isinstance(existing, dict):
        raise ValueError("policy_raw_existing_request_invalid")
    saved = existing.get(field)
    if field in existing and not isinstance(saved, Mapping):
        raise ValueError("policy_raw_existing_cost_model_snapshot_invalid")
    if field not in existing:
        paths = [request_path.parent / folder / lane for folder in ("generated_plans", "trajectories")
                 for lane in ("challenger", "incumbent")]
        paths.extend(Path(value) for key in ("generated_plan_root_base", "incumbent_generated_plan_root_base",
                     "trajectory_output_dir", "incumbent_trajectory_output_dir")
                     if isinstance(value := existing.get(key), str) and value)
        if any(path.exists() and any(path.iterdir()) for path in paths):
            raise ValueError("policy_raw_legacy_outputs_without_cost_model_snapshot")
    if prior is None:
        if frozen is None:
            return resolve_replay_cost_model_snapshot(saved)
        expected = resolve_replay_cost_model_snapshot(frozen)
        if field in existing and resolve_replay_cost_model_snapshot(saved) != expected:
            raise ValueError("policy_raw_existing_cost_model_snapshot_mismatch")
        return expected
    compare = _dict_or_empty(prior.get("policy_raw_compare"))
    identity = _dict_or_empty(compare.get("shared_execution_condition_identity"))
    if not resolve_policy_raw_execution_condition_digest(identity):
        raise ValueError("policy_raw_prior_cost_model_identity_invalid")
    inherited = resolve_replay_cost_model_snapshot({
        "commission": identity.get("commission"),
        "slippage": identity.get("slippage"),
        "model_id": identity.get("cost_model_id"),
    })
    if field in existing and resolve_replay_cost_model_snapshot(saved) != inherited:
        raise ValueError("policy_raw_existing_cost_model_snapshot_mismatch")
    return inherited


def resolve_policy_raw_sidecar_risk_snapshot(
    *, request_path: Path, prior: Mapping[str, object] | None, kind: Literal["risk", "policy"] = "risk",
    frozen: Mapping[str, object] | None = None,
) -> JsonDict:
    """Resolve the input already bound by the run, request, or prior seed."""
    from zservices.training.rl_training_runtime_schedule import (
        resolve_policy_raw_execution_condition_digest,
        validate_evaluation_risk_config_snapshot,
        validate_training_policy_config_snapshot,
    )

    field = f"evaluation_{kind}_config_snapshot"
    if kind not in {"risk", "policy"}:
        raise ValueError("policy_raw_config_snapshot_kind_invalid")
    validate = validate_evaluation_risk_config_snapshot if kind == "risk" else validate_training_policy_config_snapshot
    existing = json.loads(request_path.read_text(encoding="utf-8")) if request_path.exists() else {}
    if not isinstance(existing, dict):
        raise ValueError("policy_raw_existing_request_invalid")
    if field not in existing:
        paths = [request_path.parent / folder / lane for folder in ("generated_plans", "trajectories")
                 for lane in ("challenger", "incumbent")]
        paths.extend(Path(value) for key in ("generated_plan_root_base", "incumbent_generated_plan_root_base",
                     "trajectory_output_dir", "incumbent_trajectory_output_dir")
                     if isinstance(value := existing.get(key), str) and value)
        if any(path.exists() and any(path.iterdir()) for path in paths):
            raise ValueError(f"policy_raw_legacy_outputs_without_{kind}_snapshot")
    snapshot = existing.get(field)
    if prior is not None:
        compare = _dict_or_empty(prior.get("policy_raw_compare"))
        identity = _dict_or_empty(compare.get("shared_execution_condition_identity"))
        if not resolve_policy_raw_execution_condition_digest(identity):
            raise ValueError(f"policy_raw_prior_{kind}_snapshot_identity_invalid")
        prior_snapshot = identity.get(field)
        if field in existing and snapshot != prior_snapshot:
            raise ValueError(f"policy_raw_existing_{kind}_snapshot_mismatch")
        snapshot = prior_snapshot
    elif frozen is not None:
        config = validate(frozen)
        binding = {"schema_version": 1, "config_sha256": frozen["config_sha256"], "config": config}
        if field in existing and snapshot != binding:
            raise ValueError(f"policy_raw_existing_{kind}_snapshot_mismatch")
        return binding
    if snapshot is None and field not in existing:
        return {}
    config = validate(snapshot)
    valid_snapshot = _dict_or_empty(snapshot)
    return {"schema_version": 1, "config_sha256": valid_snapshot["config_sha256"], "config": deepcopy(config)}


def bind_policy_raw_risk_config_snapshot(
    *, request_path: Path, request_payload: JsonDict, kind: Literal["risk", "policy"] = "risk",
) -> JsonDict:
    """Persist the first effective input before any lane writes or serving calls."""
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zinfra.utils.process_lock import acquire_process_lock
    from zservices.training.rl_serving_runtime_observation import (
        capture_initial_policy_config_snapshot,
        capture_initial_risk_config_snapshot,
    )
    from zservices.training.rl_training_runtime_schedule import (
        validate_evaluation_risk_config_snapshot,
        validate_training_policy_config_snapshot,
    )

    field = f"evaluation_{kind}_config_snapshot"
    lock = acquire_process_lock(path=str(request_path.with_suffix(".risk.lock")))
    try:
        snapshot = resolve_policy_raw_sidecar_risk_snapshot(request_path=request_path, prior=None, kind=kind)
        if not snapshot:
            capture = capture_initial_risk_config_snapshot if kind == "risk" else capture_initial_policy_config_snapshot
            config, captured = capture()
            snapshot = {"schema_version": 1, "config_sha256": captured["config_sha256"], "config": config}
            validate = validate_evaluation_risk_config_snapshot if kind == "risk" else validate_training_policy_config_snapshot
            validate(snapshot)
            current = json.loads(request_path.read_text(encoding="utf-8"))
            if not isinstance(current, dict):
                raise ValueError("policy_raw_existing_request_invalid")
            updated = {**current, field: snapshot}
            AtomicFileWriter.write_text(request_path, json.dumps(updated, ensure_ascii=False, allow_nan=False, indent=2) + "\n", backup=False)
        request_payload[field] = deepcopy(snapshot)
        return snapshot
    finally:
        lock.release()


class TrainingSetupContext(TypedDict):
    meta: JsonDict
    training_tradability_snapshots: dict[str, FrozenTrainingTradabilitySnapshot]
    selection_fact: JsonDict
    curriculum_plan: JsonDict
    observation_contract: JsonDict
    action_space_identity: JsonDict
    broad_train_map_effective: dict[str, object]
    fine_map_effective: dict[str, object]
    holdout_map_effective: dict[str, object]


class _BuildCurriculumWindowPlanFn(Protocol):
    def __call__(
        self,
        *,
        meta: Mapping[str, object],
        window_days: int,
        min_rows_required: int,
    ) -> Mapping[str, object]: ...


class _ClipSymbolMapToRecentWindowFn(Protocol):
    def __call__(
        self,
        symbol_to_df: dict[str, pd.DataFrame],
        *,
        keep_days: int,
        min_rows_required: int,
    ) -> tuple[dict[str, pd.DataFrame], Mapping[str, object]]: ...


class _BuildRuntimeObservationContractFn(Protocol):
    def __call__(
        self,
        *,
        enable_fundamental: bool,
        enable_sector_features: bool,
        enable_sector_weak_moneyflow_features: bool,
        enable_sector_raw_facts: bool,
        enable_cyq_features: bool,
        enable_market_env_features: bool,
        enable_market_env_probe_features: bool,
        enable_market_env_raw_facts: bool,
        enable_market_env_raw_breadth: bool,
        enable_market_env_global_once: bool,
        enable_holding_age_context: bool,
        enable_execution_lot_context: bool = False,
        enable_execution_quantity_context: bool = False,
        enable_stock_behavior_features: bool,
        enable_distribution_risk_candidate_features: bool,
        env_family: str | None,
        seat_symbol_count: int | None,
        seat_target_position_buckets: list[float] | tuple[float, ...] | None,
    ) -> Mapping[str, object]: ...


class _BuildActionSpaceIdentityFn(Protocol):
    def __call__(
        self,
        *,
        env_family: str | None,
        action_space_family: str | None,
        target_position_buckets: list[float] | tuple[float, ...] | None,
    ) -> Mapping[str, object]: ...


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list_or_empty(value: object) -> list[object]:
    return list(value) if isinstance(value, Iterable) and not isinstance(value, str | bytes | bytearray) else []


def _int_or_default(value: object, default: int) -> int:
    if isinstance(value, str | bytes | bytearray | SupportsInt | SupportsIndex):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return int(default)
    return int(default)


def _float_list_or_empty(value: object) -> list[float]:
    out: list[float] = []
    for item in _list_or_empty(value):
        if not isinstance(item, str | SupportsFloat | SupportsIndex):
            continue
        try:
            out.append(float(item))
        except (TypeError, ValueError, OverflowError):
            continue
    return out


def _build_symbol_frame_map_content_digest(
    symbol_map: Mapping[str, pd.DataFrame],
    *,
    stage: str,
) -> JsonDict:
    digest = hashlib.sha256()
    digest.update(f"{_PREPARED_FRAME_DIGEST_CONTRACT_VERSION}\n".encode("ascii"))
    digest.update(f"pandas={pd.__version__}\nstage={stage}\n".encode("ascii"))
    row_count = 0
    column_counts: list[int] = []
    for symbol in sorted(str(value) for value in symbol_map):
        frame = symbol_map[symbol]
        if not isinstance(frame, pd.DataFrame):
            raise TypeError(f"prepared_frame_digest_requires_dataframe:{stage}:{symbol}")
        header = {
            "symbol": symbol,
            "shape": [int(frame.shape[0]), int(frame.shape[1])],
            "index_type": type(frame.index).__name__,
            "index_name": repr(frame.index.name),
            "index_dtype": str(frame.index.dtype),
            "columns": [repr(value) for value in frame.columns.tolist()],
            "dtypes": [str(value) for value in frame.dtypes.tolist()],
        }
        digest.update(
            json.dumps(
                header,
                ensure_ascii=True,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
        )
        digest.update(b"\n")
        value_hashes = pd.util.hash_pandas_object(
            frame,
            index=True,
            categorize=False,
        ).to_numpy(dtype="uint64", copy=False)
        digest.update(value_hashes.astype("<u8", copy=False).tobytes())
        digest.update(b"\n")
        row_count += int(frame.shape[0])
        column_counts.append(int(frame.shape[1]))
    return {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "stage": str(stage),
        "sha256": digest.hexdigest(),
        "pandas_version": str(pd.__version__),
        "symbol_count": int(len(symbol_map)),
        "row_count": int(row_count),
        "column_count_min": min(column_counts) if column_counts else 0,
        "column_count_max": max(column_counts) if column_counts else 0,
        "covers": ["symbol", "index", "columns", "dtype", "values"],
    }


@contextmanager
def freeze_replay_bound_market_env_inputs(
    *, registry_paths: Iterable[str], trader_types: Iterable[str], plan_dates: Iterable[str],
    allow_research_bound_facts: bool = False,
) -> Iterator[dict[str, JsonDict]]:
    """Preload both lanes before replay; serving and identities share these frames."""
    from zservices.market_env.daily_facts_runtime import use_bound_market_env_daily_facts_frames
    from zservices.training.rl_training_runtime_market_env import use_bound_raw_market_index

    frames: dict[tuple[str, str], pd.DataFrame] = {}
    raw_index_frames: dict[str, pd.DataFrame] = {}
    paths = list(dict.fromkeys(registry_paths))
    if any(not path.strip() for path in paths):
        raise ValueError("replay_market_env_registry_path_missing")
    identities = _build_replay_bound_market_env_identities(
        registry_paths=paths,
        trader_types=trader_types,
        plan_dates=plan_dates,
        bound_frames=frames,
        allow_research_bound_facts=allow_research_bound_facts,
        raw_index_frames=raw_index_frames,
    ) if paths else {}
    with use_bound_market_env_daily_facts_frames(frames=frames), use_bound_raw_market_index(raw_index_frames):
        yield identities


def _load_replay_serving_input_profile(*, registry_path: str, trader: str) -> tuple[JsonDict, dict[str, bool]]:
    """Use serving's manifest interpretation for all replay input identities."""
    from zservices.training.rl_serving_runtime import (
        _load_incumbent_entry,
        _read_json_dict,
        _resolve_host_path,
    )

    entry = _load_incumbent_entry(trader_type=trader, registry_path=Path(registry_path))
    manifest_path = str(entry.get("manifest_path") or "").strip()
    manifest = _read_json_dict(_resolve_host_path(Path(manifest_path))) if manifest_path else {}
    if not manifest:
        raise ValueError(f"replay_market_env_manifest_missing_or_invalid:{trader}")
    meta = _dict_or_empty(manifest.get("metadata"))
    signature = _dict_or_empty(meta.get("model_compatibility_signature")) or _dict_or_empty(entry.get("signature"))
    return meta, resolve_replay_serving_switches(metadata=meta, signature=signature)


def resolve_replay_serving_switches(
    *, metadata: Mapping[str, object], signature: Mapping[str, object],
) -> dict[str, bool]:
    from zservices.training.rl_serving_runtime import (
        _resolve_observation_contract,
        _resolve_serving_observation_switches,
    )

    contract = _resolve_observation_contract(meta=metadata, signature=signature)
    return _resolve_serving_observation_switches(meta=metadata, observation_contract=contract)


def resolve_replay_sector_calibration_profile(
    *, metadata: Mapping[str, object], switches: Mapping[str, object],
) -> JsonDict:
    """Describe the sector calibration consumed by one observation profile."""
    from strategies.ai_traders.trader_stable_observation import resolve_d1_sector_feature_names
    from zservices.sector.sector_feature_provider import resolve_rl_sector_calibration_binding

    names = resolve_d1_sector_feature_names(
        enable_sector_weak_moneyflow_features=bool(switches.get("enable_sector_weak_moneyflow_features")),
        enable_sector_raw_facts=bool(switches.get("enable_sector_raw_facts")),
    )
    if not switches.get("enable_sector_features") or "sector_heat_level_code" not in names:
        return {"status": "unused"}
    return dict(resolve_rl_sector_calibration_binding(metadata))


def build_replay_sector_calibration_identity(*, registry_path: str, trader_types: Iterable[str]) -> JsonDict:
    """Bind only calibration values consumed by each lane's observation."""
    identities: JsonDict = {}
    for trader in sorted(set(trader_types)):
        meta, switches = _load_replay_serving_input_profile(registry_path=registry_path, trader=trader)
        identities[trader] = resolve_replay_sector_calibration_profile(metadata=meta, switches=switches)
    return identities


def resolve_replay_market_env_version(
    *, metadata: Mapping[str, object], observation_switches: Mapping[str, bool],
) -> str | None:
    """Return None when disabled and an empty string when the required version is missing."""
    contract = _dict_or_empty(metadata.get("observation_contract"))
    counts = _dict_or_empty(contract.get("feature_group_counts"))
    declared = metadata.get("enable_market_env_features") is True or _int_or_default(counts.get("market_env"), 0) > 0
    if not observation_switches.get("enable_market_env_features") or not declared:
        return None
    return str(metadata.get("market_env_model_version_id") or "").strip()


def build_replay_bound_market_env_identity(
    *, registry_path: str, trader_types: Iterable[str], plan_dates: Iterable[str],
    bound_frames: dict[tuple[str, str], pd.DataFrame] | None = None,
    allow_research_bound_facts: bool = False,
) -> JsonDict:
    """Bind MarketEnv inputs for a single replay lane."""
    return _build_replay_bound_market_env_identities(
        registry_paths=[registry_path],
        trader_types=trader_types,
        plan_dates=plan_dates,
        bound_frames=bound_frames if bound_frames is not None else {},
        allow_research_bound_facts=allow_research_bound_facts,
    )[registry_path]


def _build_replay_bound_market_env_identities(
    *, registry_paths: list[str], trader_types: Iterable[str], plan_dates: Iterable[str],
    bound_frames: dict[tuple[str, str], pd.DataFrame], allow_research_bound_facts: bool,
    raw_index_frames: dict[str, pd.DataFrame] | None = None,
) -> dict[str, JsonDict]:
    traders = sorted(set(trader_types))
    return build_replay_bound_market_env_identities_from_profiles(
        lane_profiles={
            path: {trader: _load_replay_serving_input_profile(registry_path=path, trader=trader) for trader in traders}
            for path in registry_paths
        },
        plan_dates=plan_dates,
        bound_frames=bound_frames,
        allow_research_bound_facts=allow_research_bound_facts,
        raw_index_frames=raw_index_frames,
    )


def build_replay_bound_market_env_identities_from_profiles(
    *, lane_profiles: Mapping[str, Mapping[str, ReplayServingProfile]], plan_dates: Iterable[str],
    bound_frames: dict[tuple[str, str], pd.DataFrame], allow_research_bound_facts: bool,
    raw_index_frames: dict[str, pd.DataFrame] | None = None,
) -> dict[str, JsonDict]:
    """Plan the shared read ranges before slicing a frame for each lane's digest."""
    # These lazy imports reuse serving interpretation without loading a model or
    # importing the replay/serving dependency graph during training module setup.
    from share.contracts.market_env_contracts import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
    from zservices.market_env.daily_facts_runtime import (
        _validate_market_env_trade_date_coverage,
        build_market_env_daily_facts_frame_for_model_version,
        is_bound_market_env_coverage_missing_tail,
        load_bound_market_env_daily_facts_frame,
    )
    from zservices.trading.replay.index_service import _load_replay_generation_base_config
    from zservices.training.rl_serving_runtime_observation import required_market_env_feature_names_for_serving
    from zservices.training.rl_training_runtime_market_env import (
        _ensure_market_env_probability_feature_columns,
        _load_raw_market_index_frame,
        resolve_market_env_feature_range_start,
    )

    dates = sorted({date.fromisoformat(day) for day in plan_dates})
    if not dates:
        raise ValueError("replay_market_env_plan_dates_empty")
    cfg = _load_replay_generation_base_config()
    candidate_start = dates[0] - timedelta(days=cfg.candidate_ohlcv_lookback_days)
    end = dates[-1]
    identities: dict[str, JsonDict] = {lane: {} for lane in lane_profiles}
    profiles: list[tuple[str, str, Mapping[str, object], Mapping[str, bool], tuple[str, str]]] = []
    lane_start: dict[tuple[str, tuple[str, str]], date] = {}
    shared_start: dict[tuple[str, str], date] = {}
    shared_lookbacks: dict[tuple[str, str], set[int]] = {}
    raw_starts: dict[str, date] = {}
    for path, traders in lane_profiles.items():
        for trader, (meta, switches) in sorted(traders.items()):
            version = resolve_replay_market_env_version(metadata=meta, observation_switches=switches)
            if version is None:
                identities[path][trader] = {"status": "disabled"}
                continue
            features = _dict_or_empty(meta.get("market_env_features"))
            index = str(features.get("index_symbol") or "").strip()
            lookback_days = _int_or_default(features.get("lookback_days"), 0)
            if lookback_days <= 0:
                raise ValueError(f"replay_market_env_lookback_days_invalid:{trader}")
            key = (index, version)
            market_env_start = resolve_market_env_feature_range_start(dates[0], lookback_days).date()
            if switches.get("enable_market_env_raw_facts") or switches.get("enable_market_env_raw_breadth"):
                raw_starts[index] = min(raw_starts.get(index, market_env_start), market_env_start)
            start = min(candidate_start, market_env_start)
            lane_key = (path, key)
            lane_start[lane_key] = min(lane_start.get(lane_key, start), start)
            shared_start[key] = min(shared_start.get(key, start), start)
            shared_lookbacks.setdefault(key, set()).add(max(20, lookback_days))
            profiles.append((path, trader, meta, switches, key))

    raw_frames = raw_index_frames if raw_index_frames is not None else {}
    for index, start in raw_starts.items():
        raw_index = _load_raw_market_index_frame(
            data_manager=get_local_unified_data_manager(), index_symbol=index,
            start_date=start.isoformat(), end_date=end.isoformat(),
        )
        coverage = _validate_market_env_trade_date_coverage(
            raw_index.index, required_start_date=start.isoformat(), required_end_date=end.isoformat(),
        )
        if coverage.get("status") != "ready":
            raise ValueError(
                f"replay_raw_market_index_unavailable:{index}:{coverage.get('status')}:"
                f"{coverage.get('missing_days', [])}"
            )
        if not {"close", "volume"}.issubset(raw_index.columns):
            raise ValueError(f"replay_raw_market_index_columns_missing:{index}")
        raw_frames[index] = raw_index.loc[:, ["close", "volume"]].copy()

    required_end = pd.Timestamp(end)
    for path, trader, meta, switches, key in profiles:
        index, version = key
        start = lane_start[(path, key)]
        frame = bound_frames.get(key)
        if frame is None:
            source_frame, diag = load_bound_market_env_daily_facts_frame(
                index_symbol=index,
                model_version_id=version,
                required_start_date=str(shared_start[key]),
                required_end_date=str(end),
                validate_trade_date_coverage=True,
                # Validate the immutable source before slicing.  A previously
                # sliced frame cannot prove that its first row covered the
                # requested calendar boundary when that boundary is a weekend.
            )
            source_status = str(diag.get("status") or "")
            source_end = (
                pd.Timestamp(source_frame.index.max()).normalize()
                if not source_frame.empty
                else None
            )
            missing_tail_only = is_bound_market_env_coverage_missing_tail(diag)
            if (
                allow_research_bound_facts
                and (
                    missing_tail_only
                    or source_status in {
                        "ready",
                        "bound_data_file_missing",
                        "bound_data_file_empty",
                        "bound_range_not_covered_end",
                    }
                )
                and (source_end is None or source_end < required_end)
            ):
                lookbacks = shared_lookbacks[key]
                if len(lookbacks) != 1:
                    raise ValueError(f"replay_bound_market_env_rebuild_lookback_conflict:{index}:{version}")
                source_frame, research_diag = build_market_env_daily_facts_frame_for_model_version(
                    model_version_id=version,
                    index_symbol=index,
                    as_of_date=str(required_end.date()),
                    lookback_days=next(iter(lookbacks)),
                )
                diag = research_diag
            if source_frame.empty:
                raise ValueError(f"replay_bound_market_env_unavailable:{trader}:{diag.get('status')}")
            # Keep all historical rows needed by any serving lookback, while
            # excluding rows after the frozen evaluation window.
            frame = source_frame.loc[source_frame.index <= required_end].copy(deep=True)
            bound_frames[key] = frame
        required_start = pd.Timestamp(start).normalize()
        coverage = _validate_market_env_trade_date_coverage(
            frame.index,
            required_start_date=str(required_start.date()),
            required_end_date=str(required_end.date()),
        )
        if str(coverage.get("status") or "") != "ready":
            raise ValueError(
                f"replay_bound_market_env_unavailable:{trader}:bound_trade_date_coverage_invalid"
            )
        frame = _ensure_market_env_probability_feature_columns(frame)
        required = required_market_env_feature_names_for_serving(meta=meta, observation_switches=switches)
        probe_meta = _dict_or_empty(meta.get("market_env_probe_features"))
        probes = probe_meta.get("feature_names")
        probe_names = {str(value).strip() for value in probes} if isinstance(probes, list) and switches.get("enable_market_env_probe_features") else set()
        names = [name for name in required if name in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES or name in probe_names]
        missing = [name for name in names if name not in frame.columns]
        if missing:
            raise ValueError(f"replay_bound_market_env_features_missing:{trader}:{','.join(missing)}")
        selected = frame.loc[(frame.index >= pd.Timestamp(start)) & (frame.index <= pd.Timestamp(end)), names]
        if switches.get("enable_market_env_raw_facts") or switches.get("enable_market_env_raw_breadth"):
            features = _dict_or_empty(meta.get("market_env_features"))
            lookback = _int_or_default(features.get("lookback_days"), 0)
            raw_start = resolve_market_env_feature_range_start(dates[0], lookback)
            quotes = raw_frames[index].loc[raw_start:required_end]
            selected = selected.join(quotes.add_prefix("raw_index_"))
        identities[path][trader] = {
            "model_version_id": version, "index_symbol": index,
            "range_start": start.isoformat(), "range_end": end.isoformat(),
            "frame": _build_symbol_frame_map_content_digest({index: selected}, stage="replay_bound_market_env"),
        }
    return identities


def _validate_formal_repeat_prepared_data_identity(*, meta: Mapping[str, object]) -> None:
    """Reject changed seed-2 inputs before any model is initialized or trained."""
    if (
        str(meta.get("schedule_mode") or meta.get("mode") or "").strip().lower() != "formal"
        or _int_or_default(meta.get("repeat_index"), 0) != 2
        or not bool(meta.get("formal_repeat_confirmation_required"))
        or bool(meta.get("research_only"))
        or bool(meta.get("diagnostic_only"))
        or str(meta.get("training_release_lane") or "").strip().lower() == "research_only"
    ):
        return
    prior = _dict_or_empty(meta.get("relative_cross_seed_prior"))
    identity = _dict_or_empty(prior.get("identity"))
    selection_identity = _dict_or_empty(identity.get("selection_identity"))
    expected = _dict_or_empty(selection_identity.get("prepared_training_data_identity"))
    current = _dict_or_empty(meta.get("prepared_training_data_identity"))
    for label, payload in (("prior", expected), ("current", current)):
        if payload.get("contract_version") != _PREPARED_FRAME_DIGEST_CONTRACT_VERSION:
            raise ValueError(f"formal_repeat_prepared_data_identity_missing_or_invalid:{label}")
        validate_training_tradability_identity(payload.get("execution_facts"))
        for stage in ("stage1_broad", "stage2_fine"):
            stage_payload = _dict_or_empty(payload.get(stage))
            digest = str(stage_payload.get("sha256") or "")
            if (
                stage_payload.get("contract_version") != _PREPARED_FRAME_DIGEST_CONTRACT_VERSION
                or stage_payload.get("stage") != stage
                or len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest)
                or _int_or_default(stage_payload.get("symbol_count"), 0) <= 0
                or _int_or_default(stage_payload.get("row_count"), 0) <= 0
                or not str(stage_payload.get("pandas_version") or "")
            ):
                raise ValueError(f"formal_repeat_prepared_data_identity_missing_or_invalid:{label}:{stage}")
        if bool(meta.get("enable_market_env_features")):
            market_env_identity = _dict_or_empty(payload.get("market_env_bound_input"))
            market_env_digest = _dict_or_empty(market_env_identity.get("frame_content_digest"))
            digest_sha256 = str(market_env_digest.get("sha256") or "")
            if (
                not str(market_env_identity.get("model_version_id") or "")
                or not str(market_env_identity.get("index_symbol") or "")
                or not str(market_env_identity.get("range_start") or "")
                or not str(market_env_identity.get("range_end") or "")
                or not str(market_env_identity.get("pit_cutoff_date") or "")
                or not str(market_env_identity.get("model_training_sample_end_date") or "")
                or len(digest_sha256) != 64
                or any(char not in "0123456789abcdef" for char in digest_sha256)
            ):
                raise ValueError(f"formal_repeat_prepared_data_identity_missing_or_invalid:{label}:market_env_bound_input")
            try:
                pit_cutoff = pd.Timestamp(str(market_env_identity["pit_cutoff_date"])).normalize()
                fit_end = pd.Timestamp(str(market_env_identity["model_training_sample_end_date"])).normalize()
            except (TypeError, ValueError) as exc:
                raise ValueError(f"formal_repeat_prepared_data_identity_date_invalid:{label}:market_env_bound_input") from exc
            if fit_end > pit_cutoff:
                raise ValueError(f"formal_repeat_prepared_data_identity_not_point_in_time:{label}:market_env_bound_input")
    if expected != current:
        raise ValueError("formal_repeat_prepared_data_identity_mismatch")


def build_training_setup_context(
    *,
    meta: Mapping[str, object],
    data_root: Path,
    runtime_dir: Path,
    tt: str,
    fine_map: dict[str, pd.DataFrame],
    enable_fundamental: bool,
    enable_sector_features: bool,
    enable_sector_weak_moneyflow_features: bool,
    enable_sector_raw_facts: bool,
    enable_cyq_features: bool,
    enable_market_env_features: bool,
    enable_market_env_probe_features: bool,
    enable_market_env_raw_facts: bool,
    enable_market_env_raw_breadth: bool,
    enable_market_env_global_once: bool,
    enable_holding_age_context: bool,
    enable_execution_lot_context: bool = False,
    enable_execution_quantity_context: bool = False,
    enable_stock_behavior_features: bool,
    enable_distribution_risk_candidate_features: bool,
    universe_source: str,
    universe_symbols: list[str],
    candidate_symbols_full: list[str],
    broad_symbols: list[str],
    broad_train_map: dict[str, pd.DataFrame],
    holdout_map: dict[str, pd.DataFrame],
    fine_symbols: list[str],
    broad_stats: Mapping[str, object],
    fine_stats: Mapping[str, object],
    candidate_snapshot_facts: Mapping[str, object],
    selection_mode: str,
    selection_reuse_run_id: str,
    selection_artifact_path: Path,
    fine_selection_policy: Mapping[str, object],
    seed: int,
    max_broad: int,
    max_fine: int,
    window: int,
    min_rows_required: int,
    as_of_date: str,
    env_family: str,
    action_space_family: str,
    seat_symbol_count: int,
    seat_target_position_buckets_eff: list[float],
    observation_builder_fallback_id: str,
    started_at: str,
    git_commit: str,
    trigger: str,
    run_id: str,
    strategy_snapshot: Mapping[str, object],
    build_curriculum_window_plan_fn: _BuildCurriculumWindowPlanFn,
    clip_symbol_map_to_recent_window_fn: _ClipSymbolMapToRecentWindowFn,
    build_runtime_observation_contract_fn: _BuildRuntimeObservationContractFn,
    build_action_space_identity_fn: _BuildActionSpaceIdentityFn,
    hash_symbols_fn: Callable[[list[str]], str],
) -> TrainingSetupContext:
    meta = {
        **dict(meta),
        "data_root": str(data_root.as_posix()),
        "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
        "enable_fundamental": bool(enable_fundamental),
        "enable_sector_features": bool(enable_sector_features),
        "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
        "enable_sector_raw_facts": bool(enable_sector_raw_facts),
        "enable_cyq_features": bool(enable_cyq_features),
        "enable_market_env_features": bool(enable_market_env_features),
        "enable_market_env_probe_features": bool(enable_market_env_probe_features),
        "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
        "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
        "enable_stock_behavior_features": bool(enable_stock_behavior_features),
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "candidate_symbol_count": int(len(candidate_symbols_full)),
        "broad_symbol_count": int(len(broad_symbols)),
        "broad_train_count": int(len(broad_train_map)),
        "holdout_count": int(len(holdout_map)),
        "holdout_ratio": 0.2,
        "holdout_strategy": "seeded_ratio_split_v1",
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": hash_symbols_fn(broad_symbols),
        "fine_symbols_hash": hash_symbols_fn(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
        "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
        "candidate_snapshot_kind": str(candidate_snapshot_facts.get("candidate_snapshot_kind") or ""),
        "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
        "candidate_snapshot_requested_traders": _list_or_empty(
            candidate_snapshot_facts.get("candidate_snapshot_requested_traders")
        ),
        "candidate_snapshot_trader_counts": _dict_or_empty(
            candidate_snapshot_facts.get("candidate_snapshot_trader_counts")
        ),
        "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
        "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
        "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
        "selector_replay_identity": _dict_or_empty(candidate_snapshot_facts.get("selector_replay_identity")),
        "candidate_stock_selector_version_id": str(candidate_snapshot_facts.get("candidate_stock_selector_version_id") or ""),
        "fine_pool_policy": "required_no_broad_fallback",
        "selection_mode": selection_mode,
        "selection_reuse_run_id": selection_reuse_run_id or None,
        "selection_artifact_path": str(selection_artifact_path.as_posix()),
        "fine_selection_policy": dict(fine_selection_policy),
        "sampling": {"seed": int(seed), "max_broad_symbols": int(max_broad), "max_fine_symbols": int(max_fine)},
    }
    try:
        from zservices.training.stock_selection_quality_service import load_latest_trader_quality_manifest_summary

        meta["upstream_candidate_quality_summary"] = load_latest_trader_quality_manifest_summary(
            runtime_dir=runtime_dir,
            trader_type=str(tt),
            as_of_date=str(as_of_date or ""),
        )
    except Exception as exc:  # noqa: BLE001
        meta["upstream_candidate_quality_summary"] = {
            "status": "error",
            "trader_type": str(tt),
            "source_path": str((Path(runtime_dir) / "stock_selection_quality_last.json").as_posix()),
            "error": str(exc),
        }

    curriculum_plan = _dict_or_empty(
        build_curriculum_window_plan_fn(
            meta=meta,
            window_days=int(window),
            min_rows_required=int(min_rows_required),
        )
    )
    broad_train_map_effective, broad_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        broad_train_map,
        keep_days=_int_or_default(curriculum_plan.get("long_cycle_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    fine_map_effective, fine_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        fine_map,
        keep_days=_int_or_default(curriculum_plan.get("recent_adaptation_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    # Keep the legacy current-eval slice for compatibility with existing manifests and
    # post-training diagnostics only; it must never be interpreted as a third training
    # stage or as promotion evidence (policy-RAW paired evidence owns promotion).
    holdout_map_effective, holdout_curriculum_stats = clip_symbol_map_to_recent_window_fn(
        holdout_map if holdout_map else {},
        keep_days=_int_or_default(curriculum_plan.get("current_market_window_days"), int(window)),
        min_rows_required=int(min_rows_required),
    )
    if not broad_train_map_effective:
        broad_train_map_effective = dict(broad_train_map)
    if not holdout_map_effective:
        holdout_map_effective = dict(holdout_map if holdout_map else {})
    training_tradability_snapshots = build_training_tradability_snapshots(
        symbol_maps=[broad_train_map_effective, fine_map_effective, holdout_map],
    )
    execution_facts = build_training_tradability_identity(training_tradability_snapshots)
    market_env_features = _dict_or_empty(meta.get("market_env_features"))
    market_env_coverage = _dict_or_empty(market_env_features.get("coverage"))
    market_env_digest = _dict_or_empty(market_env_coverage.get("frame_content_digest"))
    market_env_bound_identity: JsonDict = {}
    if bool(meta.get("enable_market_env_features")):
        required_market_env_identity: JsonDict = {
            "model_version_id": str(market_env_coverage.get("model_version_id") or ""),
            "index_symbol": str(market_env_coverage.get("index_symbol") or ""),
            "range_start": str(market_env_coverage.get("range_start") or ""),
            "range_end": str(market_env_coverage.get("range_end") or ""),
            "pit_cutoff_date": str(market_env_coverage.get("pit_cutoff_date") or meta.get("as_of_date") or ""),
            "model_training_sample_end_date": str(
                market_env_coverage.get("model_training_sample_end_date")
                or _dict_or_empty(market_env_features.get("preflight")).get("model_training_sample_end_date")
                or ""
            ),
            "frame_content_digest": dict(market_env_digest),
        }
        digest_sha256 = str(market_env_digest.get("sha256") or "")
        if (
            not required_market_env_identity["model_version_id"]
            or not required_market_env_identity["index_symbol"]
            or not required_market_env_identity["range_start"]
            or not required_market_env_identity["range_end"]
            or not required_market_env_identity["pit_cutoff_date"]
            or not required_market_env_identity["model_training_sample_end_date"]
            or len(digest_sha256) != 64
            or any(char not in "0123456789abcdef" for char in digest_sha256)
        ):
            raise ValueError("prepared_market_env_bound_input_identity_missing_or_invalid")
        try:
            pit_cutoff = pd.Timestamp(str(required_market_env_identity["pit_cutoff_date"])).normalize()
            fit_end = pd.Timestamp(str(required_market_env_identity["model_training_sample_end_date"])).normalize()
        except (TypeError, ValueError) as exc:
            raise ValueError("prepared_market_env_bound_input_identity_date_invalid") from exc
        if fit_end > pit_cutoff:
            raise ValueError("prepared_market_env_bound_input_identity_not_point_in_time")
        market_env_bound_identity = required_market_env_identity
    prepared_identity: JsonDict = {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "execution_facts": execution_facts,
        "training_step_timing_semantics": RL_TRAINING_STEP_TIMING_SEMANTICS,
        "stage1_broad": _build_symbol_frame_map_content_digest(
            broad_train_map_effective,
            stage="stage1_broad",
        ),
        "stage2_fine": _build_symbol_frame_map_content_digest(
            fine_map_effective,
            stage="stage2_fine",
        ),
        "promotion_authority": "facts_only",
    }
    if bool(enable_market_env_features):
        prepared_identity["market_env_bound_input"] = market_env_bound_identity
    meta["prepared_training_data_identity"] = prepared_identity
    seed_contract = _dict_or_empty(meta.get("training_seed_contract"))
    prepared_data = _dict_or_empty(meta.get("prepared_training_data_identity"))
    seed_contract["effective_data_digest"] = {
        stage: {
            key: _dict_or_empty(prepared_data.get(stage)).get(key)
            for key in ("contract_version", "sha256", "symbol_count", "row_count", "column_count_min", "column_count_max")
        }
        for stage in ("stage1_broad", "stage2_fine")
    }
    seed_contract["execution_facts"] = dict(execution_facts)
    meta["training_seed_contract"] = seed_contract
    curriculum_plan["effective_stats"] = {
        "broad": dict(broad_curriculum_stats),
        "fine": dict(fine_curriculum_stats),
        "eval": dict(holdout_curriculum_stats),
    }
    meta["curriculum_window_plan"] = dict(curriculum_plan)
    observation_contract = _dict_or_empty(
        build_runtime_observation_contract_fn(
            enable_fundamental=bool(enable_fundamental),
            enable_sector_features=bool(enable_sector_features),
            enable_sector_weak_moneyflow_features=bool(enable_sector_weak_moneyflow_features),
            enable_sector_raw_facts=bool(enable_sector_raw_facts),
            enable_cyq_features=bool(enable_cyq_features),
            enable_market_env_features=bool(enable_market_env_features),
            enable_market_env_probe_features=bool(enable_market_env_probe_features),
            enable_market_env_raw_facts=bool(enable_market_env_raw_facts),
            enable_market_env_raw_breadth=bool(enable_market_env_raw_breadth),
            enable_market_env_global_once=bool(enable_market_env_global_once),
            enable_holding_age_context=bool(enable_holding_age_context),
            enable_execution_lot_context=bool(enable_execution_lot_context),
            enable_execution_quantity_context=bool(enable_execution_quantity_context),
            enable_stock_behavior_features=bool(enable_stock_behavior_features),
            enable_distribution_risk_candidate_features=bool(enable_distribution_risk_candidate_features),
            env_family=str(env_family),
            seat_symbol_count=int(seat_symbol_count),
            seat_target_position_buckets=list(seat_target_position_buckets_eff),
        )
    )
    meta["observation_contract"] = dict(observation_contract)
    meta["observation_schema_version"] = str(observation_contract.get("schema_version") or "")
    meta["feature_set_id"] = str(observation_contract.get("feature_set_id") or "")
    meta["observation_builder_id"] = str(
        observation_contract.get("observation_builder_id") or observation_builder_fallback_id or ""
    )
    meta["env_family_effective"] = str(observation_contract.get("env_family") or env_family)
    meta["seat_symbol_count_effective"] = _int_or_default(
        observation_contract.get("seat_symbol_count"),
        int(seat_symbol_count),
    )
    meta["seat_target_position_buckets_effective"] = _list_or_empty(
        observation_contract.get("seat_target_position_buckets")
    )
    meta["seat_target_bucket_count_effective"] = _int_or_default(
        observation_contract.get("seat_target_bucket_count"),
        0,
    )
    meta["observation_runtime_consistency"] = {"status": "pending", "failure_reason": None, "entries": []}
    action_space_identity = _dict_or_empty(
        build_action_space_identity_fn(
            env_family=str(observation_contract.get("env_family") or env_family),
            action_space_family=str(action_space_family),
            target_position_buckets=_float_list_or_empty(observation_contract.get("seat_target_position_buckets")),
        )
    )
    meta["action_space_family"] = str(action_space_identity.get("family") or "")
    meta["action_space_version"] = str(action_space_identity.get("version") or "")
    meta["action_space_projection_mode"] = str(action_space_identity.get("projection_mode") or "")

    return {
        "meta": meta,
        "training_tradability_snapshots": training_tradability_snapshots,
        "selection_fact": {
            "data_root": str(data_root.as_posix()),
            "data_layout": "raw/stock/stock_daily/symbol/*_stock_daily.csv (trade_date)",
            "enable_fundamental": bool(enable_fundamental),
            "enable_sector_features": bool(enable_sector_features),
            "enable_sector_weak_moneyflow_features": bool(enable_sector_weak_moneyflow_features),
            "enable_sector_raw_facts": bool(enable_sector_raw_facts),
            "enable_cyq_features": bool(enable_cyq_features),
            "enable_market_env_features": bool(enable_market_env_features),
            "enable_market_env_probe_features": bool(enable_market_env_probe_features),
            "enable_market_env_raw_facts": bool(enable_market_env_raw_facts),
            "enable_market_env_raw_breadth": bool(enable_market_env_raw_breadth),
            "enable_stock_behavior_features": bool(enable_stock_behavior_features),
            "universe_source": universe_source,
            "universe_symbol_count": int(len(universe_symbols)),
            "candidate_symbol_count": int(len(candidate_symbols_full)),
            "broad_symbol_count": int(len(broad_symbols)),
            "broad_train_count": int(len(broad_train_map)),
            "holdout_count": int(len(holdout_map)),
            "holdout_ratio": 0.2,
            "holdout_strategy": "seeded_ratio_split_v1",
            "training_symbol_holdout_scope": str(
                meta.get("training_symbol_holdout_scope") or "stage1_only_v1"
            ),
            "training_symbol_holdout": _dict_or_empty(
                meta.get("training_symbol_holdout")
            ),
            "fine_symbol_count": int(len(fine_symbols)),
            "broad_symbols_hash": hash_symbols_fn(broad_symbols),
            "fine_symbols_hash": hash_symbols_fn(fine_symbols),
            "broad_data_stats": broad_stats,
            "fine_data_stats": fine_stats,
            "candidate_snapshot_path": str(candidate_snapshot_facts.get("candidate_snapshot_path") or ""),
            "candidate_snapshot_name": str(candidate_snapshot_facts.get("candidate_snapshot_name") or ""),
            "candidate_snapshot_as_of_date": str(candidate_snapshot_facts.get("candidate_snapshot_as_of_date") or ""),
            "candidate_snapshot_requested_traders": _list_or_empty(
                candidate_snapshot_facts.get("candidate_snapshot_requested_traders")
            ),
            "candidate_snapshot_trader_counts": _dict_or_empty(
                candidate_snapshot_facts.get("candidate_snapshot_trader_counts")
            ),
            "candidate_snapshot_history_suffix": str(candidate_snapshot_facts.get("candidate_snapshot_history_suffix") or ""),
            "candidate_snapshot_is_partial": bool(candidate_snapshot_facts.get("candidate_snapshot_is_partial")),
            "candidate_generation_version_id": str(candidate_snapshot_facts.get("candidate_generation_version_id") or ""),
            "candidate_stock_selector_version_id": str(candidate_snapshot_facts.get("candidate_stock_selector_version_id") or ""),
            "selector_replay_identity": _dict_or_empty(candidate_snapshot_facts.get("selector_replay_identity")),
            "fine_pool_policy": "required_no_broad_fallback",
            "selection_mode": selection_mode,
            "selection_reuse_run_id": selection_reuse_run_id or None,
            "selection_artifact_path": str(selection_artifact_path.as_posix()),
            "fine_selection_policy": dict(fine_selection_policy),
            "sampling": {
                "seed": int(seed),
                "max_broad_symbols": int(max_broad),
                "max_fine_symbols": int(max_fine),
            },
        },
        "curriculum_plan": dict(curriculum_plan),
        "observation_contract": dict(observation_contract),
        "action_space_identity": dict(action_space_identity),
        "broad_train_map_effective": dict(broad_train_map_effective),
        "fine_map_effective": dict(fine_map_effective),
        "holdout_map_effective": dict(holdout_map_effective),
    }
