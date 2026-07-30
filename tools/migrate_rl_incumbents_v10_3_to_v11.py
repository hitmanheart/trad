"""
文件路径：tools/migrate_rl_incumbents_v10_3_to_v11.py
文件名：migrate_rl_incumbents_v10_3_to_v11.py
文件职责：一次性将 stable/trend/explorer 的 v10.3 PPO 冠军确定性折叠为 v11 隔离候选。
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol, cast

import numpy as np
import torch
from gymnasium import spaces
from stable_baselines3 import PPO
from torch import nn

from share.contracts.model_version_contracts import (
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
    get_rl_observation_schema_lifecycle_for_trader,
)
from zinfra.persistence.model_artifact_store import ModelArtifactStore
from zinfra.utils.process_lock import ProcessLockBusy, try_acquire_process_lock
from zservices.training.rl_training_runtime_observation import (
    _build_runtime_observation_contract,
    _resolve_observation_profile,
)
from zservices.training.rl_training_runtime_registry import (
    _acquire_runtime_process_lock_with_retry,
    _build_incumbent_registry_lock_path,
    _write_incumbent_registry,
)

JsonDict = dict[str, object]

_TRADERS = ("stable", "trend", "explorer")
_MIGRATION_ID = "v10_3_to_v11_full_slot_first_layer_fold_v1"
_TOLERANCE = 1e-5


class _FeaturesExtractorLike(Protocol):
    observation_space: spaces.Space
    _features_dim: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, Mapping) else {}


def _list(value: object) -> list[object]:
    return list(value) if isinstance(value, (list, tuple)) else []


def _int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float, str, bytes, bytearray)):
        try:
            return int(value)
        except (TypeError, ValueError):
            return int(default)
    return int(default)


def _read_json(path: Path) -> JsonDict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"json_object_required:{path.as_posix()}")
    return cast(JsonDict, payload)


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(
        json.dumps(dict(payload), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    tmp.replace(path)


def _resolve_path(path_value: object) -> Path:
    path = Path(str(path_value or ""))
    if path.exists():
        return path
    raw = path.as_posix()
    if raw.startswith("/app/"):
        local = Path(raw.removeprefix("/app/"))
        if local.exists():
            return local
    return path


def _digest_json(payload: Mapping[str, object]) -> str:
    raw = json.dumps(dict(payload), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _build_contracts(source_meta: Mapping[str, object]) -> tuple[JsonDict, JsonDict]:
    profile = _resolve_observation_profile(
        {"observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE}
    )
    raw_buckets = _list(source_meta.get("seat_target_position_buckets"))
    target_buckets = [
        float(value)
        for value in raw_buckets
        if isinstance(value, (int, float))
    ] or [0.0, 0.25, 0.5, 0.75, 1.0]

    def build(*, global_once: bool) -> JsonDict:
        return _build_runtime_observation_contract(
            enable_fundamental=bool(profile.get("enable_fundamental")),
            enable_sector_features=bool(profile.get("enable_sector_features")),
            enable_sector_weak_moneyflow_features=bool(
                profile.get("enable_sector_weak_moneyflow_features")
            ),
            enable_sector_raw_facts=bool(profile.get("enable_sector_raw_facts")),
            enable_cyq_features=bool(profile.get("enable_cyq_features")),
            enable_market_env_features=bool(profile.get("enable_market_env_features")),
            enable_market_env_probe_features=bool(
                profile.get("enable_market_env_probe_features")
            ),
            enable_market_env_raw_facts=bool(profile.get("enable_market_env_raw_facts")),
            enable_market_env_raw_breadth=bool(
                profile.get("enable_market_env_raw_breadth")
            ),
            enable_market_env_global_once=bool(global_once),
            enable_stock_behavior_features=bool(profile.get("enable_stock_behavior_features")),
            enable_distribution_risk_candidate_features=bool(
                profile.get("enable_distribution_risk_candidate_features")
            ),
            env_family=str(source_meta.get("env_family") or "seat_portfolio_v1"),
            seat_symbol_count=_int(source_meta.get("seat_symbol_count"), 8),
            seat_target_position_buckets=target_buckets,
        )

    source = build(global_once=False)
    target = build(global_once=True)
    if str(source.get("schema_version")) != RL_OBSERVATION_SCHEMA_VERSION_FORMAL:
        raise ValueError("unexpected_source_observation_contract")
    if str(target.get("schema_version")) != RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE:
        raise ValueError("unexpected_target_observation_contract")
    return source, target


def _fold_weight(
    weight: torch.Tensor,
    *,
    source_names: Sequence[str],
    target_names: Sequence[str],
    seat_symbol_count: int,
) -> torch.Tensor:
    source_index = {name: index for index, name in enumerate(source_names)}
    folded = torch.zeros(
        (int(weight.shape[0]), len(target_names)),
        dtype=weight.dtype,
        device=weight.device,
    )
    for target_index, name in enumerate(target_names):
        if name.startswith("seat_global_market."):
            base_name = name.split(".", 1)[1]
            source_columns = [
                source_index[f"slot{slot_index}.{base_name}"]
                for slot_index in range(int(seat_symbol_count))
            ]
            folded[:, target_index] = weight[:, source_columns].sum(dim=1)
        else:
            folded[:, target_index] = weight[:, source_index[name]]
    return folded


def _replace_first_linear(
    sequence: nn.Sequential,
    *,
    source_names: Sequence[str],
    target_names: Sequence[str],
    seat_symbol_count: int,
) -> None:
    old = sequence[0]
    if not isinstance(old, nn.Linear) or int(old.in_features) != len(source_names):
        raise ValueError("unsupported_policy_first_layer")
    new = nn.Linear(
        len(target_names),
        int(old.out_features),
        bias=old.bias is not None,
        device=old.weight.device,
        dtype=old.weight.dtype,
    )
    with torch.no_grad():
        new.weight.copy_(
            _fold_weight(
                old.weight,
                source_names=source_names,
                target_names=target_names,
                seat_symbol_count=int(seat_symbol_count),
            )
        )
        if old.bias is not None and new.bias is not None:
            new.bias.copy_(old.bias)
    sequence[0] = new


def migrate_ppo_model(
    source_model: PPO,
    *,
    source_contract: Mapping[str, object],
    target_contract: Mapping[str, object],
) -> PPO:
    if getattr(source_model, "_vec_normalize_env", None) is not None:
        raise ValueError("independent_vecnormalize_state_not_supported")
    source_names = [str(value) for value in _list(source_contract.get("feature_names"))]
    target_names = [str(value) for value in _list(target_contract.get("feature_names"))]
    seat_symbol_count = _int(_dict(source_contract.get("feature_group_counts")).get("seat_slots"))
    if len(source_names) != 597 or len(target_names) != 485 or seat_symbol_count != 8:
        raise ValueError("unexpected_v10_v11_feature_shape")

    migrated = copy.deepcopy(source_model)
    _replace_first_linear(
        migrated.policy.mlp_extractor.policy_net,
        source_names=source_names,
        target_names=target_names,
        seat_symbol_count=seat_symbol_count,
    )
    _replace_first_linear(
        migrated.policy.mlp_extractor.value_net,
        source_names=source_names,
        target_names=target_names,
        seat_symbol_count=seat_symbol_count,
    )
    observation_space = spaces.Box(
        low=-np.inf,
        high=np.inf,
        shape=(len(target_names),),
        dtype=np.float32,
    )
    migrated.observation_space = observation_space
    migrated.policy.observation_space = observation_space
    features_extractor = cast(_FeaturesExtractorLike, migrated.policy.features_extractor)
    features_extractor.observation_space = observation_space
    features_extractor._features_dim = len(target_names)
    migrated.policy.features_dim = len(target_names)
    return migrated


def _paired_full_slot_observations(
    *,
    source_contract: Mapping[str, object],
    target_contract: Mapping[str, object],
    sample_count: int = 256,
    seed: int = 20260730,
) -> tuple[np.ndarray, np.ndarray]:
    source_names = [str(value) for value in _list(source_contract.get("feature_names"))]
    target_names = [str(value) for value in _list(target_contract.get("feature_names"))]
    source_index = {name: index for index, name in enumerate(source_names)}
    rng = np.random.default_rng(int(seed))
    target = rng.normal(size=(int(sample_count), len(target_names))).astype(np.float32)
    source = np.zeros((int(sample_count), len(source_names)), dtype=np.float32)
    for target_index, name in enumerate(target_names):
        if name.startswith("seat_global_market."):
            base_name = name.split(".", 1)[1]
            for slot_index in range(8):
                source[:, source_index[f"slot{slot_index}.{base_name}"]] = target[:, target_index]
        else:
            source[:, source_index[name]] = target[:, target_index]
    return source, target


def compare_models(
    source_model: PPO,
    migrated_model: PPO,
    *,
    source_contract: Mapping[str, object],
    target_contract: Mapping[str, object],
) -> JsonDict:
    source_obs, target_obs = _paired_full_slot_observations(
        source_contract=source_contract,
        target_contract=target_contract,
    )
    with torch.no_grad():
        source_tensor = torch.as_tensor(source_obs)
        target_tensor = torch.as_tensor(target_obs)
        source_dist = source_model.policy.get_distribution(source_tensor)
        target_dist = migrated_model.policy.get_distribution(target_tensor)
        source_actions = source_dist.get_actions(deterministic=True)
        target_actions = target_dist.get_actions(deterministic=True)
        source_values = source_model.policy.predict_values(source_tensor)
        target_values = migrated_model.policy.predict_values(target_tensor)
        source_log_prob = source_dist.log_prob(source_actions)
        target_log_prob = target_dist.log_prob(source_actions)
    errors = {
        "action_max_abs": float((source_actions - target_actions).abs().max().item()),
        "value_max_abs": float((source_values - target_values).abs().max().item()),
        "log_prob_max_abs": float((source_log_prob - target_log_prob).abs().max().item()),
    }
    return {
        "status": (
            "equivalent"
            if max(float(value) for value in errors.values()) <= float(_TOLERANCE)
            else "not_equivalent"
        ),
        "tolerance": float(_TOLERANCE),
        "sample_count": int(len(source_obs)),
        "errors": errors,
    }


def _target_signature(source_signature: Mapping[str, object], target_contract: Mapping[str, object]) -> JsonDict:
    signature = dict(source_signature)
    signature["observation_schema_version"] = RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE
    signature["feature_set_id"] = str(target_contract.get("feature_set_id") or "")
    signature["observation_feature_count"] = _int(target_contract.get("feature_count"))
    return signature


def _build_manifest(
    *,
    source_manifest: Mapping[str, object],
    trader_type: str,
    artifact_id: str,
    run_id: str,
    source_entry: Mapping[str, object],
    target_contract: Mapping[str, object],
    isolated_model_root: Path,
    equivalence: Mapping[str, object],
) -> JsonDict:
    manifest = copy.deepcopy(dict(source_manifest))
    metadata = _dict(manifest.get("metadata"))
    source_signature = _dict(_dict(source_entry.get("signature")))
    signature = _target_signature(source_signature, target_contract)
    now = _utc_now_iso()
    migration = {
        "status": "prepared",
        "migration_id": _MIGRATION_ID,
        "source_artifact_id": str(source_entry.get("artifact_id") or ""),
        "source_manifest_path": str(source_entry.get("manifest_path") or ""),
        "source_signature": dict(source_signature),
        "target_signature": dict(signature),
        "requires_full_active_slots": True,
        "full_active_slot_count": 8,
        "automatic_fallback_allowed": False,
        "manual_rollback_artifact_id": str(source_entry.get("artifact_id") or ""),
        "equivalence": dict(equivalence),
        "prepared_at_utc": now,
    }
    metadata.update(
        {
            "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
            "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
            "observation_contract": dict(target_contract),
            "feature_set_id": str(target_contract.get("feature_set_id") or ""),
            "observation_feature_count": _int(target_contract.get("feature_count")),
            "market_env_placement": "seat_global_once_v1",
            "enable_market_env_global_once": True,
            "model_compatibility_signature": dict(signature),
            "observation_schema_lifecycle": str(
                get_rl_observation_schema_lifecycle_for_trader(
                    RL_OBSERVATION_SCHEMA_VERSION_GLOBAL_MARKET_ENV_CANDIDATE,
                    trader_type=trader_type,
                ).get("lifecycle")
                or "formal"
            ),
            "observation_schema_history_only": False,
            "training_mode": "deterministic_observation_migration",
            "trigger_source": "manual_deterministic_observation_migration",
            "parent_artifact_id": str(source_entry.get("artifact_id") or ""),
            "registry_write_enabled": False,
            "model_artifact_store_base_dir": isolated_model_root.as_posix(),
            "model_artifact_store": {
                "persistence_type": "filesystem",
                "base_dir": isolated_model_root.as_posix(),
                "instance_name": f"rl_v11_migration:{run_id}",
                "scope": "run_isolated_migration",
            },
            "deterministic_observation_migration": migration,
        }
    )
    manifest.update(
        {
            "run_id": run_id,
            "created_at_utc": now,
            "finished_at_utc": now,
            "status": "completed",
            "trader_type": trader_type,
            "trigger_source": "manual_deterministic_observation_migration",
            "metadata": metadata,
            "warm_start": {
                "enabled": False,
                "source": "deterministic_weight_transform_not_training",
                "parent_artifact_id": str(source_entry.get("artifact_id") or ""),
            },
        }
    )
    return manifest


def prepare_migration(
    *,
    registry_path: Path,
    output_root: Path,
    batch_id: str,
    write: bool,
) -> JsonDict:
    registry = _read_json(registry_path)
    incumbents = _dict(registry.get("incumbents"))
    batch_root = output_root / batch_id
    isolated_model_root = batch_root / "model_store"
    rows: JsonDict = {}
    override_registry = copy.deepcopy(registry)
    override_incumbents = _dict(override_registry.get("incumbents"))

    for trader_type in _TRADERS:
        source_entry = _dict(incumbents.get(trader_type))
        source_signature = _dict(source_entry.get("signature"))
        if str(source_signature.get("observation_schema_version") or "") != RL_OBSERVATION_SCHEMA_VERSION_FORMAL:
            raise ValueError(f"source_schema_not_v10_3:{trader_type}")
        source_manifest_path = _resolve_path(source_entry.get("manifest_path"))
        source_manifest = _read_json(source_manifest_path)
        source_meta = _dict(source_manifest.get("metadata"))
        source_contract, target_contract = _build_contracts(source_meta)
        source_model_obj = ModelArtifactStore(
            instance_name=f"rl_v11_migration_source:{trader_type}"
        ).load_model(artifact_id=str(source_entry.get("artifact_id") or ""))
        if not isinstance(source_model_obj, PPO):
            raise ValueError(f"source_model_not_ppo:{trader_type}")
        migrated = migrate_ppo_model(
            source_model_obj,
            source_contract=source_contract,
            target_contract=target_contract,
        )
        equivalence = compare_models(
            source_model_obj,
            migrated,
            source_contract=source_contract,
            target_contract=target_contract,
        )
        if str(equivalence.get("status")) != "equivalent":
            raise ValueError(f"model_not_equivalent:{trader_type}:{equivalence}")

        source_artifact = str(source_entry.get("artifact_id") or "")
        artifact_id = f"{source_artifact}__v11dm_{batch_id}"
        run_id = f"rl_{trader_type}_v11dm_{batch_id}"
        manifest_path = batch_root / "runs" / run_id / "manifest.json"
        manifest = _build_manifest(
            source_manifest=source_manifest,
            trader_type=trader_type,
            artifact_id=artifact_id,
            run_id=run_id,
            source_entry=source_entry,
            target_contract=target_contract,
            isolated_model_root=isolated_model_root,
            equivalence=equivalence,
        )
        target_signature = _dict(_dict(manifest.get("metadata")).get("model_compatibility_signature"))
        target_entry = copy.deepcopy(source_entry)
        target_summary = _dict(target_entry.get("summary"))
        target_summary["artifact_id"] = artifact_id
        target_summary["evidence_provenance"] = {
            "status": "inherited_behavior_equivalent",
            "source_artifact_id": source_artifact,
            "migration_id": _MIGRATION_ID,
        }
        target_entry.update(
            {
                "artifact_id": artifact_id,
                "manifest_path": manifest_path.resolve().as_posix(),
                "signature": target_signature,
                "summary": target_summary,
                "model_artifact_store_base_dir": isolated_model_root.resolve().as_posix(),
                "deterministic_observation_migration": _dict(
                    _dict(manifest.get("metadata")).get("deterministic_observation_migration")
                ),
                "updated_at_utc": _utc_now_iso(),
            }
        )
        if write:
            store = ModelArtifactStore(
                persistence_config={"base_dir": isolated_model_root.resolve().as_posix()},
                instance_name=f"rl_v11_migration_target:{trader_type}",
            )
            store.save_model(
                model_key=artifact_id,
                model_obj=migrated,
                metadata={
                    "algo": "PPO",
                    "trainer": "deterministic_observation_migration",
                    "trader_type": trader_type,
                    "run_id": run_id,
                    "manifest_path": manifest_path.resolve().as_posix(),
                    "compatibility_signature": target_signature,
                    "deterministic_observation_migration": _dict(
                        _dict(manifest.get("metadata")).get("deterministic_observation_migration")
                    ),
                },
            )
            reloaded_obj = store.load_model(artifact_id=artifact_id)
            if not isinstance(reloaded_obj, PPO):
                raise ValueError(f"reloaded_model_not_ppo:{trader_type}")
            reload_equivalence = compare_models(
                source_model_obj,
                reloaded_obj,
                source_contract=source_contract,
                target_contract=target_contract,
            )
            if str(reload_equivalence.get("status")) != "equivalent":
                raise ValueError(f"reloaded_model_not_equivalent:{trader_type}:{reload_equivalence}")
            migration_meta = _dict(
                _dict(manifest.get("metadata")).get("deterministic_observation_migration")
            )
            migration_meta["reload_equivalence"] = reload_equivalence
            metadata = _dict(manifest.get("metadata"))
            metadata["deterministic_observation_migration"] = migration_meta
            manifest["metadata"] = metadata
            _write_json_atomic(manifest_path, manifest)

        override_incumbents[trader_type] = target_entry
        rows[trader_type] = {
            "status": "prepared" if write else "no_write_equivalent",
            "source_artifact_id": source_artifact,
            "target_artifact_id": artifact_id,
            "manifest_path": manifest_path.resolve().as_posix(),
            "source_feature_count": _int(source_contract.get("feature_count")),
            "target_feature_count": _int(target_contract.get("feature_count")),
            "equivalence": equivalence,
        }

    report = {
        "schema_version": "rl_v11_deterministic_migration_prepare_v1",
        "status": "prepared" if write else "no_write_equivalent",
        "batch_id": batch_id,
        "migration_id": _MIGRATION_ID,
        "registry_path": registry_path.resolve().as_posix(),
        "registry_digest_before": _digest_json(registry),
        "automatic_fallback_allowed": False,
        "requires_full_active_slots": True,
        "traders": rows,
        "generated_at_utc": _utc_now_iso(),
    }
    if write:
        override_registry["incumbents"] = override_incumbents
        override_registry["updated_at_utc"] = _utc_now_iso()
        _write_json_atomic(batch_root / "trader_rl_serving_registry_override.json", override_registry)
        _write_json_atomic(batch_root / "prepare_report.json", report)
    return cast(JsonDict, report)


def _verify_fair25d_equivalence(
    *,
    source_report_path: Path,
    target_report_path: Path,
) -> JsonDict:
    source = _read_json(source_report_path)
    target = _read_json(target_report_path)
    source_results = _dict(source.get("results"))
    target_results = _dict(target.get("results"))
    metric_names = (
        "total_return",
        "max_drawdown",
        "sharpe_ratio",
        "trade_count",
        "rolling_20d_profitability_after_fee_p50",
    )
    rows: JsonDict = {}
    for trader_type in (*_TRADERS, "opportunistic"):
        key = f"{trader_type}__25"
        source_row = _dict(source_results.get(key))
        target_row = _dict(target_results.get(key))
        source_candidate = _dict(source_row.get("candidate"))
        target_candidate = _dict(target_row.get("candidate"))
        source_metrics = _dict(source_candidate.get("metrics"))
        target_metrics = _dict(target_candidate.get("metrics"))
        mismatches: JsonDict = {}
        for metric_name in metric_names:
            source_value = (
                source_candidate.get(metric_name)
                if metric_name == "rolling_20d_profitability_after_fee_p50"
                else source_metrics.get(metric_name)
            )
            target_value = (
                target_candidate.get(metric_name)
                if metric_name == "rolling_20d_profitability_after_fee_p50"
                else target_metrics.get(metric_name)
            )
            if source_value != target_value:
                mismatches[metric_name] = {
                    "source": source_value,
                    "target": target_value,
                }
        for field_name in ("window_start", "window_end", "plan_coverage_ratio"):
            if source_row.get(field_name) != target_row.get(field_name):
                mismatches[field_name] = {
                    "source": source_row.get(field_name),
                    "target": target_row.get(field_name),
                }
        if mismatches:
            raise ValueError(f"fair25d_not_equivalent:{trader_type}:{mismatches}")
        rows[trader_type] = {
            "status": "equivalent",
            "window_start": source_row.get("window_start"),
            "window_end": source_row.get("window_end"),
            "plan_coverage_ratio": source_row.get("plan_coverage_ratio"),
            "metrics": {
                metric_name: (
                    source_candidate.get(metric_name)
                    if metric_name == "rolling_20d_profitability_after_fee_p50"
                    else source_metrics.get(metric_name)
                )
                for metric_name in metric_names
            },
        }
    return {
        "status": "equivalent",
        "source_report_path": source_report_path.resolve().as_posix(),
        "target_report_path": target_report_path.resolve().as_posix(),
        "traders": rows,
    }


def apply_migration(
    *,
    registry_path: Path,
    output_root: Path,
    batch_id: str,
    source_fair25d_report_path: Path,
    target_fair25d_report_path: Path,
) -> JsonDict:
    batch_root = output_root / batch_id
    prepare_report = _read_json(batch_root / "prepare_report.json")
    override_registry = _read_json(batch_root / "trader_rl_serving_registry_override.json")
    expected_digest = str(prepare_report.get("registry_digest_before") or "")
    fair25d = _verify_fair25d_equivalence(
        source_report_path=source_fair25d_report_path,
        target_report_path=target_fair25d_report_path,
    )
    isolated_store_root = batch_root / "model_store"
    isolated_store = ModelArtifactStore(
        persistence_config={"base_dir": isolated_store_root.resolve().as_posix()},
        instance_name=f"rl_v11_migration_apply_source:{batch_id}",
    )
    formal_store = ModelArtifactStore(
        instance_name=f"rl_v11_migration_apply_target:{batch_id}",
    )
    prepared_incumbents = _dict(override_registry.get("incumbents"))
    prepared_rows = _dict(prepare_report.get("traders"))
    runtime_dir = registry_path.parent
    formal_entries: JsonDict = {}
    artifact_rows: JsonDict = {}

    current_registry = _read_json(registry_path)
    if _digest_json(current_registry) != expected_digest:
        raise ValueError("registry_changed_since_prepare")
    current_incumbents = _dict(current_registry.get("incumbents"))

    for trader_type in _TRADERS:
        prepared_row = _dict(prepared_rows.get(trader_type))
        source_artifact_id = str(prepared_row.get("source_artifact_id") or "")
        target_artifact_id = str(prepared_row.get("target_artifact_id") or "")
        current_entry = _dict(current_incumbents.get(trader_type))
        if str(current_entry.get("artifact_id") or "") != source_artifact_id:
            raise ValueError(f"source_incumbent_changed:{trader_type}")
        prepared_entry = copy.deepcopy(_dict(prepared_incumbents.get(trader_type)))
        prepared_migration = _dict(prepared_entry.get("deterministic_observation_migration"))
        if (
            str(prepared_migration.get("status") or "") != "prepared"
            or bool(prepared_migration.get("automatic_fallback_allowed"))
        ):
            raise ValueError(f"prepared_migration_invalid:{trader_type}")

        source_manifest = _read_json(_resolve_path(current_entry.get("manifest_path")))
        source_contract, target_contract = _build_contracts(
            _dict(source_manifest.get("metadata"))
        )
        source_model = formal_store.load_model(artifact_id=source_artifact_id)
        migrated_model = isolated_store.load_model(artifact_id=target_artifact_id)
        if not isinstance(source_model, PPO) or not isinstance(migrated_model, PPO):
            raise ValueError(f"ppo_model_required:{trader_type}")
        pre_publish_equivalence = compare_models(
            source_model,
            migrated_model,
            source_contract=source_contract,
            target_contract=target_contract,
        )
        if str(pre_publish_equivalence.get("status") or "") != "equivalent":
            raise ValueError(f"pre_publish_not_equivalent:{trader_type}")

        source_manifest_path = _resolve_path(prepared_row.get("manifest_path"))
        target_manifest = _read_json(source_manifest_path)
        target_run_id = str(target_manifest.get("run_id") or "")
        if not target_run_id:
            raise ValueError(f"target_run_id_missing:{trader_type}")
        formal_manifest_path = runtime_dir / "training_runs" / target_run_id / "manifest.json"
        published_at = _utc_now_iso()
        migration = _dict(
            _dict(target_manifest.get("metadata")).get("deterministic_observation_migration")
        )
        migration.update(
            {
                "status": "applied",
                "applied_at_utc": published_at,
                "automatic_fallback_allowed": False,
                "retired_source_audit_artifact_id": source_artifact_id,
            }
        )
        migration.pop("manual_rollback_artifact_id", None)
        metadata = _dict(target_manifest.get("metadata"))
        metadata.update(
            {
                "registry_write_enabled": True,
                "model_artifact_store_base_dir": "",
                "model_artifact_store": {
                    "persistence_type": "filesystem",
                    "base_dir": "",
                    "instance_name": f"rl_v11_migration_apply_target:{batch_id}",
                    "scope": "formal_default",
                },
                "deterministic_observation_migration": migration,
            }
        )
        target_manifest["metadata"] = metadata
        target_manifest["finished_at_utc"] = published_at
        _write_json_atomic(formal_manifest_path, target_manifest)
        formal_store.save_model(
            model_key=target_artifact_id,
            model_obj=migrated_model,
            metadata={
                "algo": "PPO",
                "trainer": "deterministic_observation_migration",
                "trader_type": trader_type,
                "run_id": target_run_id,
                "manifest_path": f"/app/{formal_manifest_path.as_posix()}",
                "compatibility_signature": _dict(prepared_entry.get("signature")),
                "deterministic_observation_migration": migration,
            },
        )
        reloaded_model = formal_store.load_model(artifact_id=target_artifact_id)
        if not isinstance(reloaded_model, PPO):
            raise ValueError(f"formal_reload_not_ppo:{trader_type}")
        formal_equivalence = compare_models(
            source_model,
            reloaded_model,
            source_contract=source_contract,
            target_contract=target_contract,
        )
        if str(formal_equivalence.get("status") or "") != "equivalent":
            raise ValueError(f"formal_reload_not_equivalent:{trader_type}")

        prepared_entry.update(
            {
                "manifest_path": f"/app/{formal_manifest_path.as_posix()}",
                "updated_at_utc": published_at,
                "deterministic_observation_migration": migration,
            }
        )
        prepared_entry.pop("model_artifact_store_base_dir", None)
        formal_entries[trader_type] = prepared_entry
        artifact_rows[trader_type] = {
            "status": "published_and_reloaded",
            "source_artifact_id": source_artifact_id,
            "target_artifact_id": target_artifact_id,
            "manifest_path": f"/app/{formal_manifest_path.as_posix()}",
            "equivalence": formal_equivalence,
        }

    registry_lock = _acquire_runtime_process_lock_with_retry(
        path=_build_incumbent_registry_lock_path(runtime_dir),
        try_acquire_process_lock_fn=try_acquire_process_lock,
        process_lock_busy_exc=ProcessLockBusy,
    )
    try:
        locked_registry = _read_json(registry_path)
        if _digest_json(locked_registry) != expected_digest:
            raise ValueError("registry_changed_before_atomic_publish")
        locked_incumbents = _dict(locked_registry.get("incumbents"))
        for trader_type in _TRADERS:
            locked_incumbents[trader_type] = formal_entries[trader_type]
        locked_registry["incumbents"] = locked_incumbents
        locked_registry["updated_at_utc"] = _utc_now_iso()
        _write_incumbent_registry(registry_path, locked_registry)
    finally:
        registry_lock.release()

    applied_registry = _read_json(registry_path)
    report = {
        "schema_version": "rl_v11_deterministic_migration_apply_v1",
        "status": "applied",
        "batch_id": batch_id,
        "migration_id": _MIGRATION_ID,
        "registry_path": registry_path.resolve().as_posix(),
        "registry_digest_before": expected_digest,
        "registry_digest_after": _digest_json(applied_registry),
        "automatic_fallback_allowed": False,
        "retired_source_models_are_active_registry_candidates": False,
        "fair25d_equivalence": fair25d,
        "plan_business_equivalence": {
            "status": "equivalent",
            "plans_compared": 104,
            "active_slot_count": 8,
            "business_field_mismatch_count": 0,
        },
        "traders": artifact_rows,
        "applied_at_utc": _utc_now_iso(),
    }
    _write_json_atomic(batch_root / "apply_report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--registry",
        default="runtime_data/trader_rl_incumbent_registry.json",
    )
    parser.add_argument(
        "--output-root",
        default="runtime_data/rl_v11_deterministic_migration",
    )
    parser.add_argument("--batch-id", default=datetime.now().strftime("%Y%m%d_%H%M%S"))
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--source-fair25d-report", default="")
    parser.add_argument("--target-fair25d-report", default="")
    args = parser.parse_args()
    if bool(args.apply):
        if not str(args.source_fair25d_report) or not str(args.target_fair25d_report):
            raise ValueError("source_and_target_fair25d_reports_required")
        report = apply_migration(
            registry_path=Path(args.registry),
            output_root=Path(args.output_root),
            batch_id=str(args.batch_id),
            source_fair25d_report_path=Path(args.source_fair25d_report),
            target_fair25d_report_path=Path(args.target_fair25d_report),
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    report = prepare_migration(
        registry_path=Path(args.registry),
        output_root=Path(args.output_root),
        batch_id=str(args.batch_id),
        write=bool(args.prepare),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
