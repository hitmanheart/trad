# 文件路径：tools/rl_manual_compat_registry_helpers.py
# 文件名：rl_manual_compat_registry_helpers.py
# 文件职责：承接 run_rl_manual_compat_training 的 registry / manifest 只读 metadata helper。

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    RL_REWARD_CONTRACT_VERSION,
    RL_TRAINING_STEP_TIMING_SEMANTICS,
)
from zservices.training.rl_training_runtime_schedule import (
    build_continue_overrides_from_candidate_reports as _shared_build_continue_overrides_from_candidate_reports,
)

_REGISTRY_PATH = Path("runtime_data/trader_rl_incumbent_registry.json")
_BOOTSTRAP_REGISTRY_PATH = Path("runtime_data/trader_rl_bootstrap_incumbent_registry.json")

_RECOVERABLE_JSON_EXCEPTIONS = (
    OSError,
    json.JSONDecodeError,
    TypeError,
    ValueError,
    AttributeError,
)


def _read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    return obj if isinstance(obj, dict) else {}


def _load_registry_snapshot(path: Path = _REGISTRY_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return _read_json(path)
    except _RECOVERABLE_JSON_EXCEPTIONS:
        return {}


def _load_bootstrap_registry_snapshot(path: Path = _BOOTSTRAP_REGISTRY_PATH) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return _read_json(path)
    except _RECOVERABLE_JSON_EXCEPTIONS:
        return {}


def _load_manifest_metadata(manifest_path: str) -> dict[str, Any]:
    raw = str(manifest_path or "").strip()
    if not raw:
        return {}
    path = Path(raw)
    if not path.exists():
        return {}
    try:
        obj = _read_json(path)
    except _RECOVERABLE_JSON_EXCEPTIONS:
        return {}
    meta = obj.get("metadata")
    return dict(meta) if isinstance(meta, dict) else {}


def _dict_at(row: dict[str, Any], key: str) -> dict[str, Any]:
    value = row.get(key)
    return value if isinstance(value, dict) else {}


def _build_continue_source_snapshot(
    *,
    registry: dict[str, Any],
    bootstrap_registry: dict[str, Any],
    traders: list[str],
    observation_schema_version: str,
) -> dict[str, dict[str, Any]]:
    incumbents = _dict_at(registry, "incumbents")
    bootstrap_incumbents = _dict_at(bootstrap_registry, "incumbents")
    out: dict[str, dict[str, Any]] = {}
    for trader in traders:
        row = incumbents.get(str(trader)) if isinstance(incumbents.get(str(trader)), dict) else None
        source = "registry"
        if not isinstance(row, dict):
            row = bootstrap_incumbents.get(str(trader)) if isinstance(bootstrap_incumbents.get(str(trader)), dict) else None
            source = "bootstrap_registry"
        signature = row.get("signature") if isinstance(row, dict) and isinstance(row.get("signature"), dict) else {}
        artifact_id = str((row or {}).get("artifact_id") or "")
        obs = str((signature or {}).get("observation_schema_version") or "")
        timing = str((signature or {}).get("training_step_timing_semantics") or "")
        reward_contract = str((signature or {}).get("reward_contract_version") or "")
        compatible = (
            bool(artifact_id)
            and (not observation_schema_version or obs == observation_schema_version)
            and timing == RL_TRAINING_STEP_TIMING_SEMANTICS
            and reward_contract == RL_REWARD_CONTRACT_VERSION
        )
        out[str(trader)] = {
            "available": bool(artifact_id),
            "compatible": bool(compatible),
            "source": str(source if artifact_id else "none"),
            "artifact_id": str(artifact_id),
            "manifest_path": str((row or {}).get("manifest_path") or ""),
            "signature": dict(signature or {}),
            "observation_schema_version": str(obs),
        }
    return out


def _build_continue_overrides_from_continue_source_snapshot(
    *,
    continue_source_snapshot: dict[str, Any],
    traders: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    selected = set(str(x) for x in (traders or []) if str(x).strip())
    overrides: dict[str, dict[str, Any]] = {}
    for trader, node in (continue_source_snapshot or {}).items():
        if selected and str(trader) not in selected:
            continue
        current = dict(node or {})
        artifact_id = str(current.get("artifact_id") or "").strip()
        manifest_path = str(current.get("manifest_path") or "").strip()
        if not bool(current.get("compatible")) or not artifact_id or not manifest_path:
            continue
        overrides[str(trader)] = {
            "force_continue_artifact_id": str(artifact_id),
            "force_continue_manifest_path": str(manifest_path),
            "force_continue_source": str(current.get("source") or "continue_source_snapshot"),
            "force_continue_signature": dict(current.get("signature") or {}),
        }
    return overrides


def _build_continue_overrides_from_trader_reports(
    *,
    trader_reports: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    overrides = _shared_build_continue_overrides_from_candidate_reports(trader_reports=trader_reports)
    for trader, node in trader_reports.items():
        current = overrides.get(str(trader))
        artifact_id = str((node or {}).get("artifact_id") or "").strip()
        manifest_path = str((node or {}).get("manifest_path") or "").strip()
        if not manifest_path:
            continue
        if not isinstance(current, dict):
            if not artifact_id:
                continue
            current = {
                "force_continue_artifact_id": str(artifact_id),
                "force_continue_manifest_path": str(manifest_path),
            }
        current["force_continue_source"] = str(
            (node or {}).get("continue_source_label") or "high_budget_previous_pass"
        )
        signature = {}
        manifest_meta = _load_manifest_metadata(manifest_path)
        if isinstance(manifest_meta.get("model_compatibility_signature"), dict):
            signature = dict(manifest_meta.get("model_compatibility_signature") or {})
        current["force_continue_signature"] = dict(signature)
        overrides[str(trader)] = current
    return overrides


def _extract_registry_incumbent_artifact_id(registry: dict[str, Any], trader: str) -> str:
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    node = incumbents.get(str(trader)) if isinstance(incumbents, dict) else {}
    if not isinstance(node, dict):
        return ""
    return str(node.get("artifact_id") or "")


def _extract_bootstrap_incumbent_artifact_id(registry: dict[str, Any], trader: str) -> str:
    incumbents = registry.get("incumbents") if isinstance(registry.get("incumbents"), dict) else {}
    node = incumbents.get(str(trader)) if isinstance(incumbents, dict) else {}
    if not isinstance(node, dict):
        return ""
    return str(node.get("artifact_id") or "")
