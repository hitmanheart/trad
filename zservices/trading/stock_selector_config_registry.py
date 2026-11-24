"""StockSelector 配置版本注册表。

该注册表用于选择器配置的渐进治理：按 env_tag 管理“当前生产版本”。
当前重点能力：
- 读取当前生效配置；
- 手工 adopt 已审核的 LGBM manifest，并固定各 trader 的模型路径；
- 避免 production 因目录里“最新文件”变化而误吃未审核模型。
"""

from __future__ import annotations

import json
import os
import pickle
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import date, datetime
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
    STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR,
    STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
    STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
    STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION,
)
from zinfra.utils.atomic_file_writer import AtomicFileWriter
from zinfra.utils.process_lock import ProcessLock, ProcessLockBusy, try_acquire_process_lock
from zservices.training.lgbm_training_runtime_ranker_config import LGBM_TARGET_ENCODING_DEFAULT

_SELECTOR_REGISTRY_LOCK_TIMEOUT_SECONDS = 30.0
_SELECTOR_REGISTRY_LOCK_POLL_SECONDS = 0.1
_SELECTOR_ACTIVATION_TIMEZONE = ZoneInfo("Asia/Shanghai")

_STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE = "supervised"
_STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION = STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION
_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
_STYLE_FIT_SHADOW_DEFAULT_STATUS = "supervised_shadow_pending_refresh"
_STYLE_FIT_SHADOW_METADATA_KEYS = (
    "style_fit_source_mode",
    "style_fit_shadow_version_id",
    "style_fit_shadow_label_version",
    "style_fit_shadow_artifact_path",
    "style_fit_shadow_trained_at",
    "style_fit_shadow_status",
    "style_fit_shadow_refreshed_at",
)


def _selector_registry_lock_path(*, base_dir: str | Path, env_tag: str) -> Path:
    safe_env_tag = (str(env_tag or "global") or "global").replace("/", "_").replace("\\", "_")
    return Path(base_dir) / "tmp" / "locks" / f"stock_selector_registry__{safe_env_tag}.lock"


@contextmanager
def _selector_registry_write_lock(*, base_dir: str | Path, env_tag: str) -> Iterator[ProcessLock]:
    """Serialize selector registry read-modify-write operations."""
    lock_path = _selector_registry_lock_path(base_dir=base_dir, env_tag=env_tag)
    deadline = time.monotonic() + float(_SELECTOR_REGISTRY_LOCK_TIMEOUT_SECONDS)
    lock: ProcessLock | None = None
    while lock is None:
        lock = try_acquire_process_lock(path=str(lock_path.as_posix()))
        if lock is not None:
            break
        if time.monotonic() >= deadline:
            raise ProcessLockBusy(f"stock_selector_registry_lock_busy:{lock_path.as_posix()}")
        time.sleep(float(_SELECTOR_REGISTRY_LOCK_POLL_SECONDS))
    try:
        yield lock
    finally:
        lock.release()


_SELECTOR_EXPLANATION_METADATA_KEYS = (
    "feature_scope_details_by_trader",
    "effective_feature_cols_by_trader",
)
JsonDict = dict[str, object]
_MIXED_BY_TRADER = "mixed_by_trader"


def _validate_formal_adopt_manifest(manifest: Mapping[str, object]) -> None:
    training_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
    for source in (manifest, training_snapshot):
        if source.get("research_only") is True:
            raise ValueError("research_only_manifest_not_adoptable:research_only")
        release_lane = str(
            source.get("release_lane") or source.get("training_release_lane") or ""
        ).strip().lower()
        if release_lane == "research_only":
            raise ValueError("research_only_manifest_not_adoptable:release_lane")
        if source.get("registry_write_enabled") is False:
            raise ValueError("research_only_manifest_not_adoptable:registry_write_disabled")

    target_encoding = str(
        manifest.get("target_encoding")
        or training_snapshot.get("target_encoding")
        or LGBM_TARGET_ENCODING_DEFAULT
    ).strip()
    if target_encoding != LGBM_TARGET_ENCODING_DEFAULT:
        raise ValueError("research_only_manifest_not_adoptable:target_encoding")
    if manifest.get("allow_experimental_research_label_families") is True or (
        training_snapshot.get("allow_experimental_research_label_families") is True
    ):
        raise ValueError("research_only_manifest_not_adoptable:experimental_label_family")


def _is_valid_style_fit_shadow_status(status: str | None) -> bool:
    text = str(status or "").strip()
    return bool(text) and (text.startswith("supervised_shadow") or text == "stale_previous_version_kept" or text == "supervised_shadow_train_failed_keep_current")


def _extract_valid_style_fit_shadow_metadata(metadata: Mapping[str, object] | None) -> dict[str, str] | None:
    meta = dict(metadata or {})
    source_mode = str(meta.get("style_fit_source_mode") or "").strip().lower()
    if source_mode != "supervised":
        return None
    version_id = str(meta.get("style_fit_shadow_version_id") or "").strip()
    artifact_path = str(meta.get("style_fit_shadow_artifact_path") or "").strip()
    if not version_id or not artifact_path or artifact_path == _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH:
        return None
    status = str(meta.get("style_fit_shadow_status") or "").strip()
    if not _is_valid_style_fit_shadow_status(status):
        return None
    resolved = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_version_id": version_id,
        "style_fit_shadow_label_version": str(meta.get("style_fit_shadow_label_version") or _STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION).strip(),
        "style_fit_shadow_artifact_path": artifact_path,
        "style_fit_shadow_trained_at": str(meta.get("style_fit_shadow_trained_at") or "").strip(),
        "style_fit_shadow_status": status,
        "style_fit_shadow_refreshed_at": str(meta.get("style_fit_shadow_refreshed_at") or meta.get("style_fit_shadow_trained_at") or "").strip(),
    }
    design_version = str(meta.get("style_fit_shadow_design_version") or "").strip()
    if design_version:
        resolved["style_fit_shadow_design_version"] = design_version
    return resolved


def _read_json_dict(path: Path) -> JsonDict:
    try:
        if not path.exists() or not path.is_file():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _as_dict(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return list(value) if isinstance(value, list) else []


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _host_path_from_container_path(raw: str | Path | None) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.startswith("/app/"):
        text = text[len("/app/") :]
    return Path(text)


def _resolve_path_from_base(*, base_dir: str | Path, raw: str | Path | None) -> Path | None:
    text = str(raw or "").strip()
    if not text:
        return None
    path = Path(text)
    if path.is_absolute() and path.exists():
        return path
    base = Path(base_dir)
    candidates: list[Path] = []
    host_path = _host_path_from_container_path(text)
    if host_path is not None and str(host_path) != text:
        if base.name == "runtime_data":
            candidates.append(base.parent / host_path)
        else:
            candidates.append(base / host_path)
        candidates.append(host_path)
    relative_from_absolute = Path(*path.parts[1:]) if path.is_absolute() and len(path.parts) > 1 else None
    if relative_from_absolute is not None:
        if base.name == "runtime_data":
            candidates.append(base.parent / relative_from_absolute)
        else:
            candidates.append(base / relative_from_absolute)
        candidates.append(relative_from_absolute)
    if base.name == "runtime_data":
        candidates.append(base.parent / path)
    candidates.append(base / path)
    candidates.append(path)
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0] if candidates else None


def _runtime_relative_path(*, base_dir: str | Path, path: Path) -> str:
    base = Path(base_dir)
    runtime_root = base if base.name == "runtime_data" else (base / "runtime_data")
    try:
        return (Path("runtime_data") / path.relative_to(runtime_root)).as_posix()
    except ValueError:
        return path.as_posix()


def _normalize_model_path_identity(value: object) -> str:
    text = str(value or "").strip().replace("\\", "/")
    if text.startswith("/app/"):
        text = text[len("/app/") :]
    return text.casefold()


def _yyyymmdd_to_iso_date(value: object) -> str:
    text = str(value or "").strip()
    if len(text) != 8 or not text.isdigit():
        return ""
    try:
        return datetime.strptime(text, "%Y%m%d").date().isoformat()
    except ValueError:
        return ""


def _resolve_style_fit_shadow_metadata(*, manifest: Mapping[str, object], selector_version_id: str) -> dict[str, str]:
    source_mode = str(manifest.get("style_fit_source_mode") or _STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE).strip().lower() or _STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE
    if source_mode != "supervised":
        source_mode = _STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE
    fallback_now = datetime.now().isoformat()
    trained_at = str(manifest.get("style_fit_shadow_trained_at") or manifest.get("timestamp") or manifest.get("generated_at") or fallback_now).strip()
    refreshed_at = str(manifest.get("style_fit_shadow_refreshed_at") or trained_at).strip()
    version_id = str(manifest.get("style_fit_shadow_version_id") or "").strip()
    if not version_id or not version_id.startswith("supervised_shadow::"):
        version_id = f"{source_mode}_shadow::{selector_version_id}"
    label_version = str(manifest.get("style_fit_shadow_label_version") or _STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION).strip()
    if label_version != _STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION:
        label_version = _STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION
    status = str(manifest.get("style_fit_shadow_status") or _STYLE_FIT_SHADOW_DEFAULT_STATUS).strip()
    if not _is_valid_style_fit_shadow_status(status):
        status = _STYLE_FIT_SHADOW_DEFAULT_STATUS
    resolved = {
        "style_fit_source_mode": str(source_mode),
        "style_fit_shadow_version_id": str(version_id).strip(),
        "style_fit_shadow_label_version": str(label_version).strip(),
        "style_fit_shadow_artifact_path": str(manifest.get("style_fit_shadow_artifact_path") or _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH).strip(),
        "style_fit_shadow_trained_at": str(trained_at),
        "style_fit_shadow_status": str(status).strip(),
        "style_fit_shadow_refreshed_at": str(refreshed_at),
    }
    design_version = str(manifest.get("style_fit_shadow_design_version") or "").strip()
    if design_version:
        resolved["style_fit_shadow_design_version"] = design_version
    return resolved


def _style_fit_shadow_metadata_complete(metadata: Mapping[str, object]) -> bool:
    return all(str(metadata.get(key) or "").strip() for key in _STYLE_FIT_SHADOW_METADATA_KEYS)


def _selector_model_matrix_metadata_complete(metadata: Mapping[str, object]) -> bool:
    return isinstance(metadata.get("shared_selector_base"), dict) and isinstance(metadata.get("per_trader_overrides"), dict) and isinstance(metadata.get("selector_model_matrix_by_trader"), dict)


def _selector_explanation_metadata_complete(metadata: Mapping[str, object]) -> bool:
    return all(isinstance(metadata.get(key), dict) for key in _SELECTOR_EXPLANATION_METADATA_KEYS)


def _load_model_feature_cols(
    *,
    base_dir: str | Path,
    model_path: str | Path | None,
) -> list[str]:
    resolved = _resolve_path_from_base(base_dir=base_dir, raw=model_path)
    if resolved is None or not resolved.exists() or not resolved.is_file():
        return []
    try:
        with resolved.open("rb") as f:
            payload = pickle.load(f)
    except (
        OSError,
        pickle.PickleError,
        EOFError,
        AttributeError,
        TypeError,
        ValueError,
        ImportError,
        ModuleNotFoundError,
    ):
        return []
    if not isinstance(payload, dict):
        return []
    return [str(col) for col in list(payload.get("feature_cols") or []) if str(col)]


def _build_selector_explanation_metadata(
    *,
    base_dir: str | Path,
    manifest: Mapping[str, object],
    model_paths_by_trader: Mapping[str, object],
    feature_scope_by_trader: Mapping[str, object],
    feature_scope_signature_by_trader: Mapping[str, object],
    current_metadata: Mapping[str, object] | None = None,
) -> JsonDict:
    current_meta = dict(current_metadata or {})
    raw_manifest_details = _as_dict(manifest.get("feature_scope_details_by_trader"))
    current_details = _as_dict(current_meta.get("feature_scope_details_by_trader"))
    current_effective = _as_dict(current_meta.get("effective_feature_cols_by_trader"))
    feature_scope_details_by_trader: dict[str, JsonDict] = {}
    effective_feature_cols_by_trader: dict[str, list[str]] = {}
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_key = str(trader_type)
        manifest_detail = dict(_as_dict(raw_manifest_details.get(trader_key)))
        current_detail = dict(_as_dict(current_details.get(trader_key)))
        detail = dict(current_detail)
        detail.update(manifest_detail)
        model_path_value = model_paths_by_trader.get(trader_key)
        feature_cols = _load_model_feature_cols(
            base_dir=base_dir,
            model_path=model_path_value if isinstance(model_path_value, (str, Path)) else None,
        )
        if not feature_cols:
            feature_cols = [str(col) for col in _as_list(detail.get("feature_cols")) if str(col)]
        if not feature_cols:
            feature_cols = [str(col) for col in _as_list(current_effective.get(trader_key)) if str(col)]
        detail["scope_id"] = str(feature_scope_by_trader.get(trader_key) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        detail["feature_scope_signature"] = str(feature_scope_signature_by_trader.get(trader_key) or feature_scope_by_trader.get(trader_key) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        detail["excluded_feature_groups"] = [str(item) for item in _as_list(detail.get("excluded_feature_groups")) if str(item)]
        detail["excluded_features"] = [str(item) for item in _as_list(detail.get("excluded_features")) if str(item)]
        detail["resolved_excluded_feature_names"] = [str(item) for item in _as_list(detail.get("resolved_excluded_feature_names")) if str(item)]
        detail["feature_cols"] = list(feature_cols)
        detail["fit_reason"] = str(detail.get("fit_reason") or "").strip()
        detail["expected_money_improvement"] = str(detail.get("expected_money_improvement") or "").strip()
        detail["risk_guardrail"] = str(detail.get("risk_guardrail") or "").strip()
        feature_scope_details_by_trader[trader_key] = detail
        effective_feature_cols_by_trader[trader_key] = list(feature_cols)
    return {
        "feature_scope_details_by_trader": feature_scope_details_by_trader,
        "effective_feature_cols_by_trader": effective_feature_cols_by_trader,
    }


def _build_selector_model_matrix_metadata(
    *,
    model_paths_by_trader: Mapping[str, object],
    feature_scope_by_trader: Mapping[str, object],
    feature_scope_signature_by_trader: Mapping[str, object],
    label_version_by_trader: Mapping[str, object],
    training_profile_id: str,
    feature_set_version: str,
    feature_set_version_by_trader: Mapping[str, object] | None = None,
    price_adjustment_semantics: str = "",
    price_adjustment_semantics_by_trader: Mapping[str, object] | None = None,
    label_family_version: str,
    training_profile_id_by_trader: Mapping[str, object] | None = None,
    train_window_months_by_trader: Mapping[str, object] | None = None,
    manifest_path_by_trader: Mapping[str, object] | None = None,
    manifest_as_of_date_by_trader: Mapping[str, object] | None = None,
    target_traders: set[str] | None = None,
) -> JsonDict:
    targets = set(target_traders or set())
    shared_selector_base: JsonDict = {
        "selector_engine": "lgbm_ranker",
        "feature_scope_id": STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
        "training_profile_id": str(training_profile_id or ""),
        "feature_set_version": str(feature_set_version or ""),
        "price_adjustment_semantics": str(price_adjustment_semantics or ""),
        "label_family_version": str(label_family_version or ""),
    }
    selector_model_matrix_by_trader: dict[str, JsonDict] = {}
    per_trader_overrides: dict[str, JsonDict] = {}
    shared_traders: list[str] = []
    for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
        trader_key = str(trader_type)
        scope_id = str(feature_scope_by_trader.get(trader_key) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
        label_version = str(label_version_by_trader.get(trader_key) or "")
        model_path = str(model_paths_by_trader.get(trader_key) or "")
        override_kinds: list[str] = []
        if scope_id != STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID:
            override_kinds.append("feature_scope")
        if label_version:
            override_kinds.append("label_version")
        if trader_key in targets:
            override_kinds.append("targeted_adopt")
        selector_model_matrix_by_trader[trader_key] = {
            "model_path": model_path,
            "training_profile_id": str(_as_dict(training_profile_id_by_trader).get(trader_key) or training_profile_id or ""),
            "train_window_months": _as_dict(train_window_months_by_trader).get(trader_key),
            "manifest_path": str(_as_dict(manifest_path_by_trader).get(trader_key) or ""),
            "manifest_as_of_date": str(_as_dict(manifest_as_of_date_by_trader).get(trader_key) or ""),
            "feature_scope_id": scope_id,
            "feature_scope_signature": str(feature_scope_signature_by_trader.get(trader_key) or ""),
            "feature_set_version": str(_as_dict(feature_set_version_by_trader).get(trader_key) or feature_set_version or ""),
            "price_adjustment_semantics": str(_as_dict(price_adjustment_semantics_by_trader).get(trader_key) or price_adjustment_semantics or ""),
            "label_version": label_version,
            "inherits_shared_feature_scope": scope_id == STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
            "override_kinds": list(dict.fromkeys(override_kinds)),
        }
        if scope_id == STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID:
            shared_traders.append(trader_key)
        if override_kinds:
            per_trader_overrides[trader_key] = dict(selector_model_matrix_by_trader[trader_key])
    shared_selector_base["traders_using_shared_feature_scope"] = shared_traders
    return {
        "shared_selector_base": shared_selector_base,
        "per_trader_overrides": per_trader_overrides,
        "selector_model_matrix_by_trader": selector_model_matrix_by_trader,
    }


def _resolve_per_trader_lineage(
    *,
    current_metadata: Mapping[str, object],
    manifest: Mapping[str, object],
    manifest_path: str | None,
    target_traders: set[str],
) -> JsonDict:
    parameter_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
    candidate_price_input_identity_by_trader = _as_dict(manifest.get("price_input_identity_by_trader"))
    candidate_values = {
        "training_profile_id": str(manifest.get("training_profile_id") or ""),
        "train_window_months": parameter_snapshot.get("train_window_months", manifest.get("train_window_months")),
        "manifest_path": str(manifest_path or ""),
        "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
        "feature_set_version": str(manifest.get("feature_set_version") or STOCK_SELECTION_LGBM_FEATURE_SET_VERSION),
        "price_adjustment_semantics": str(manifest.get("price_adjustment_semantics") or parameter_snapshot.get("price_adjustment_semantics") or STOCK_SELECTION_PRICE_ADJUSTMENT_RAW),
        "price_input_identity": _as_dict(manifest.get("price_input_identity")),
    }
    fallback_values: JsonDict = {
        "feature_set_version": STOCK_SELECTION_LGBM_FEATURE_SET_VERSION,
        "price_adjustment_semantics": STOCK_SELECTION_PRICE_ADJUSTMENT_RAW,
        "price_input_identity": {},
    }
    result: JsonDict = {}
    for field, candidate_value in candidate_values.items():
        current_by_trader = _as_dict(current_metadata.get(f"{field}_by_trader"))
        fallback = current_metadata.get(field, fallback_values.get(field))
        values: JsonDict = {}
        for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
            trader_key = str(trader_type)
            if not target_traders or trader_key in target_traders:
                if field == "price_input_identity" and trader_key in candidate_price_input_identity_by_trader:
                    values[trader_key] = candidate_price_input_identity_by_trader[trader_key]
                else:
                    values[trader_key] = candidate_value
            else:
                values[trader_key] = current_by_trader.get(trader_key, fallback)
        result[f"{field}_by_trader"] = values
    return result


def _uniform_per_trader_lineage_value(values: Mapping[str, object]) -> object:
    ordered = [values.get(str(trader_type)) for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES]
    if not ordered:
        return ""
    first = ordered[0]
    return first if all(value == first for value in ordered[1:]) else _MIXED_BY_TRADER


def _discover_matching_supervised_shadow_metadata(
    *,
    base_dir: str | Path,
    selector_version_id: str,
) -> dict[str, str] | None:
    selector_key = str(selector_version_id or "").strip()
    if not selector_key:
        return None
    base = Path(base_dir)
    candidate_dirs: list[Path] = []
    if base.name == "runtime_data":
        candidate_dirs.append(base / "style_fit_shadow_supervised")
    else:
        candidate_dirs.append(base / "runtime_data" / "style_fit_shadow_supervised")
        candidate_dirs.append(base / "style_fit_shadow_supervised")
    manifests: list[Path] = []
    for root in candidate_dirs:
        if root.exists():
            manifests.extend(root.glob("*_style_fit_shadow_manifest__*.json"))
    manifests = sorted(set(manifests), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in manifests:
        payload = _read_json_dict(path)
        if str(payload.get("selector_version_id") or "").strip() != selector_key:
            continue
        if str(payload.get("design_version") or "").strip() != STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION:
            continue
        if str(payload.get("style_fit_shadow_design_version") or "").strip() != (STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION):
            continue
        version_id = str(payload.get("style_fit_shadow_version_id") or "").strip()
        expected_version_prefix = f"supervised_shadow::{STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION}::{selector_key}::"
        if not version_id.startswith(expected_version_prefix) or not version_id.removeprefix(expected_version_prefix):
            continue
        trained_at = str(payload.get("timestamp") or payload.get("generated_at") or "").strip()
        artifact_rel = _runtime_relative_path(base_dir=base_dir, path=path)
        return {
            "style_fit_source_mode": "supervised",
            "style_fit_shadow_version_id": version_id,
            "style_fit_shadow_design_version": STYLE_FIT_SHADOW_SUPERVISED_DESIGN_VERSION,
            "style_fit_shadow_label_version": str(payload.get("label_version") or STYLE_FIT_SHADOW_SUPERVISED_LABEL_VERSION).strip(),
            "style_fit_shadow_artifact_path": str(artifact_rel),
            "style_fit_shadow_trained_at": str(trained_at),
            "style_fit_shadow_status": "supervised_shadow_trained",
            "style_fit_shadow_refreshed_at": str(trained_at),
        }
    return None


def _write_style_fit_shadow_metadata_to_manifest(
    *,
    base_dir: str | Path,
    manifest_path: str | Path | None,
    shadow_metadata: Mapping[str, object],
) -> None:
    path = _resolve_path_from_base(base_dir=base_dir, raw=manifest_path)
    if path is None or not path.exists() or not path.is_file():
        return
    payload = _read_json_dict(path)
    if not payload:
        return
    changed = False
    for key in (
        "style_fit_source_mode",
        "style_fit_shadow_version_id",
        "style_fit_shadow_design_version",
        "style_fit_shadow_label_version",
        "style_fit_shadow_artifact_path",
        "style_fit_shadow_trained_at",
        "style_fit_shadow_status",
        "style_fit_shadow_refreshed_at",
    ):
        new_value = str(shadow_metadata.get(key) or "").strip()
        if not new_value:
            continue
        if str(payload.get(key) or "").strip() == new_value:
            continue
        payload[key] = new_value
        changed = True
    if changed:
        _safe_write_json(path, payload)


def _resolve_current_style_fit_shadow_metadata(
    current: Mapping[str, object],
    *,
    base_dir: str | Path,
    history: Sequence[Mapping[str, object]] | None = None,
) -> dict[str, str]:
    metadata = _as_dict(current.get("metadata"))
    seed: JsonDict = {}
    manifest_path = str(metadata.get("manifest_path") or "").strip()
    if manifest_path:
        resolved_manifest = _resolve_path_from_base(base_dir=base_dir, raw=manifest_path)
        if resolved_manifest is not None:
            seed.update(_read_json_dict(resolved_manifest))
    seed.update(dict(metadata))
    selector_version_id = str(current.get("version_id") or seed.get("version_id") or "unknown_selector").strip()
    resolved = _resolve_style_fit_shadow_metadata(
        manifest=seed,
        selector_version_id=selector_version_id or "unknown_selector",
    )
    supervised_shadow = _discover_matching_supervised_shadow_metadata(
        base_dir=base_dir,
        selector_version_id=selector_version_id or "unknown_selector",
    )
    if supervised_shadow:
        if (
            str(resolved.get("style_fit_source_mode") or "").strip() != "supervised"
            or not _is_valid_style_fit_shadow_status(str(resolved.get("style_fit_shadow_status") or ""))
            or str(resolved.get("style_fit_shadow_artifact_path") or "").strip() == _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH
        ):
            resolved = {**dict(resolved), **dict(supervised_shadow)}
    if str(resolved.get("style_fit_shadow_artifact_path") or "").strip() == _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH:
        fallback = _extract_valid_style_fit_shadow_metadata(metadata)
        if not fallback:
            for row in list(history or [])[::-1]:
                row_meta = _as_dict(row.get("metadata"))
                fallback = _extract_valid_style_fit_shadow_metadata(row_meta)
                if fallback:
                    break
        if fallback:
            resolved = {
                **dict(fallback),
                "style_fit_shadow_status": "stale_previous_version_kept",
            }
    return resolved


def _target_traders_from_metadata(metadata: Mapping[str, object]) -> set[str]:
    raw = metadata.get("targeted_adopt_trader_types")
    if not isinstance(raw, list):
        return set()
    return {str(item).strip() for item in raw if str(item).strip()}


class StockSelectorConfigRegistry:
    def __init__(self, *, base_dir: str = "runtime_data") -> None:
        self.base_dir = str(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _get_registry_path(self, env_tag: str) -> str:
        safe = (env_tag or "global").replace("/", "_")
        return os.path.join(self.base_dir, f"stock_selector_registry__{safe}.json")

    def _load(self, env_tag: str) -> JsonDict:
        path = self._get_registry_path(env_tag)
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}

    def _save(self, env_tag: str, data: Mapping[str, object]) -> None:
        path = self._get_registry_path(env_tag)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        content = json.dumps(data, ensure_ascii=False, indent=2)
        AtomicFileWriter.write_text(path, content, encoding="utf-8", backup=False)

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
        try:
            with _selector_registry_write_lock(base_dir=self.base_dir, env_tag=env_tag):
                self._ensure_bootstrap_defaults_unlocked(env_tag=env_tag)
        except ProcessLockBusy:
            current = self._load(env_tag).get("current")
            if isinstance(current, dict):
                return
            raise

    def _ensure_bootstrap_defaults_unlocked(self, *, env_tag: str) -> None:
        data = self._load(env_tag)
        changed = False
        if "current" not in data:
            data["current"] = {
                "version_id": "lgbm_ranker_formal_default",
                "config": {"lgbm_ranker_enabled": True},
                "metadata": {
                    "selector_engine": "lgbm_ranker",
                    "design_version": STOCK_SELECTION_LGBM_DESIGN_VERSION,
                    "training_profile_id": STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
                    "note": "bootstrap_default_formal_lgbm_6m",
                },
            }
            changed = True
        current = data.get("current")
        if isinstance(current, dict):
            metadata = _as_dict(current.get("metadata"))
            history_raw = data.get("history")
            history: list[JsonDict] = [dict(row) for row in history_raw if isinstance(row, dict)] if isinstance(history_raw, list) else []
            resolved_shadow = _resolve_current_style_fit_shadow_metadata(
                current,
                base_dir=self.base_dir,
                history=history,
            )
            if not _style_fit_shadow_metadata_complete(metadata) or any(str(metadata.get(key) or "").strip() != str(resolved_shadow.get(key) or "").strip() for key in _STYLE_FIT_SHADOW_METADATA_KEYS):
                current["metadata"] = {
                    **dict(metadata),
                    **resolved_shadow,
                }
                _write_style_fit_shadow_metadata_to_manifest(
                    base_dir=self.base_dir,
                    manifest_path=str(_as_dict(current.get("metadata")).get("manifest_path") or metadata.get("manifest_path") or ""),
                    shadow_metadata=resolved_shadow,
                )
                data["current"] = current
                changed = True
            metadata = _as_dict(current.get("metadata"))
            current_config = _as_dict(current.get("config"))
            model_paths = _as_dict(current_config.get("lgbm_ranker_model_paths"))
            if model_paths and not _selector_model_matrix_metadata_complete(metadata):
                matrix_metadata = _build_selector_model_matrix_metadata(
                    model_paths_by_trader=dict(model_paths),
                    feature_scope_by_trader=_as_dict(metadata.get("feature_scope_by_trader")),
                    feature_scope_signature_by_trader=_as_dict(metadata.get("feature_scope_signature_by_trader")),
                    label_version_by_trader=_as_dict(metadata.get("label_version_by_trader")),
                    training_profile_id=str(metadata.get("training_profile_id") or ""),
                    feature_set_version=str(metadata.get("feature_set_version") or ""),
                    label_family_version=str(metadata.get("label_family_version") or ""),
                    training_profile_id_by_trader=_as_dict(metadata.get("training_profile_id_by_trader")),
                    train_window_months_by_trader=_as_dict(metadata.get("train_window_months_by_trader")),
                    manifest_path_by_trader=_as_dict(metadata.get("manifest_path_by_trader")),
                    manifest_as_of_date_by_trader=_as_dict(metadata.get("manifest_as_of_date_by_trader")),
                    target_traders=_target_traders_from_metadata(metadata),
                )
                current["metadata"] = {
                    **dict(metadata),
                    **matrix_metadata,
                }
                data["current"] = current
                changed = True
            metadata = _as_dict(current.get("metadata"))
            if model_paths and not _selector_explanation_metadata_complete(metadata):
                manifest_payload = _read_json_dict(
                    _resolve_path_from_base(
                        base_dir=self.base_dir,
                        raw=str(metadata.get("manifest_path") or ""),
                    )
                    or Path()
                )
                explanation_metadata = _build_selector_explanation_metadata(
                    base_dir=self.base_dir,
                    manifest=manifest_payload,
                    model_paths_by_trader=dict(model_paths),
                    feature_scope_by_trader=_as_dict(metadata.get("feature_scope_by_trader")),
                    feature_scope_signature_by_trader=_as_dict(metadata.get("feature_scope_signature_by_trader")),
                    current_metadata=metadata,
                )
                current["metadata"] = {
                    **dict(metadata),
                    **explanation_metadata,
                }
                data["current"] = current
                changed = True
        if changed:
            self._save(env_tag, data)

    def get_current(self, env_tag: str) -> JsonDict | None:
        data = self._load(env_tag)
        current = data.get("current")
        return current if isinstance(current, dict) else None

    def resolve_current_activation(self, *, env_tag: str) -> JsonDict:
        """Return the first causal plan-date boundary for the current selector matrix."""
        current = self.get_current(env_tag)
        if not isinstance(current, dict):
            return {
                "status": "blocked",
                "reason": "current_selector_registry_entry_missing",
                "facts_only": True,
            }
        version_id = str(current.get("version_id") or "").strip()
        updated_at = str(current.get("updated_at") or "").strip()
        # Registry write time is audit metadata, not a causal market-data
        # boundary.  A boundary is valid only when the producer explicitly
        # records activation_date (for example, a forward deployment event).
        explicit_activation_date = str(current.get("activation_date") or "").strip()
        try:
            activation_date = date.fromisoformat(explicit_activation_date).isoformat()
        except ValueError:
            activation_date = ""
        config = _as_dict(current.get("config"))
        model_paths = {
            str(trader): str(path).strip().replace("\\", "/")
            for trader, path in _as_dict(config.get("lgbm_ranker_model_paths")).items()
            if str(trader).strip() and str(path).strip()
        }
        if not version_id or not activation_date:
            return {
                "status": "blocked",
                "reason": "current_selector_registry_activation_missing",
                "version_id": version_id,
                "registry_updated_at": updated_at,
                "facts_only": True,
            }
        return {
            "status": "ok",
            "reason": "current_selector_registry_activation_resolved",
            "version_id": version_id,
            "registry_updated_at": updated_at,
            "plan_dates_must_be_strictly_after": activation_date,
            "model_path_by_trader": model_paths,
            "semantics": "explicit_activation_date_strictly_before_plan_date_v2",
            "facts_only": True,
        }

    def get_history(self, env_tag: str) -> list[JsonDict]:
        data = self._load(env_tag)
        history = data.get("history")
        if not isinstance(history, list):
            return []
        return [dict(item) for item in history if isinstance(item, dict)]

    def resolve_model_manifest_lineage(
        self,
        *,
        env_tag: str,
        trader_type: str,
        model_path: str,
        selector_version_id: str = "",
    ) -> JsonDict:
        trader_key = str(trader_type or "").strip()
        target_model = _normalize_model_path_identity(model_path)
        target_selector_version = str(selector_version_id or "").strip()
        if not trader_key or not target_model:
            return {"status": "blocked", "reason": "selector_model_identity_missing"}

        current = self.get_current(env_tag)
        entries = ([dict(current)] if isinstance(current, dict) else []) + list(reversed(self.get_history(env_tag)))
        last_reason = "selector_model_registry_entry_not_found"
        for entry in entries:
            entry_version = str(entry.get("version_id") or "").strip()
            if target_selector_version and entry_version != target_selector_version:
                continue
            config = _as_dict(entry.get("config"))
            metadata = _as_dict(entry.get("metadata"))
            matrix_row = _as_dict(_as_dict(metadata.get("selector_model_matrix_by_trader")).get(trader_key))
            entry_model_path = str(_as_dict(config.get("lgbm_ranker_model_paths")).get(trader_key) or matrix_row.get("model_path") or "").strip()
            if _normalize_model_path_identity(entry_model_path) != target_model:
                continue

            manifest_paths = _as_dict(metadata.get("manifest_path_by_trader"))
            override_row = _as_dict(_as_dict(metadata.get("per_trader_overrides")).get(trader_key))
            manifest_raw = str(manifest_paths.get(trader_key) or matrix_row.get("manifest_path") or override_row.get("manifest_path") or metadata.get("manifest_path") or "").strip()
            explicit_manifest_path = _resolve_path_from_base(
                base_dir=self.base_dir,
                raw=manifest_raw,
            )
            if explicit_manifest_path is None:
                last_reason = "selector_model_manifest_missing"
                continue
            registry_date = str(
                _as_dict(metadata.get("manifest_as_of_date_by_trader")).get(trader_key) or matrix_row.get("manifest_as_of_date") or override_row.get("manifest_as_of_date") or ""
            ).strip()
            manifest = _read_json_dict(explicit_manifest_path)
            if not manifest:
                last_reason = "selector_model_manifest_missing"
                continue
            model_rows = [
                _as_dict(row)
                for row in _as_list(manifest.get("models"))
                if isinstance(row, dict) and str(row.get("trader_type") or "").strip() == trader_key and _normalize_model_path_identity(row.get("model_path")) == target_model
            ]
            if len(model_rows) != 1:
                last_reason = "selector_model_manifest_identity_mismatch"
                continue

            manifest_date = str(manifest.get("as_of_date") or "").strip()
            dataset_stats = _as_dict(_as_dict(manifest.get("dataset_stats_by_trader")).get(trader_key))
            dataset_date = _yyyymmdd_to_iso_date(_as_dict(dataset_stats.get("config")).get("end_yyyymmdd"))
            if not manifest_date or not dataset_date:
                last_reason = "selector_model_data_cutoff_missing"
                continue
            if manifest_date != dataset_date or (registry_date and registry_date != manifest_date):
                last_reason = "selector_model_data_cutoff_mismatch"
                continue
            model_row = model_rows[0]
            return {
                "status": "ready",
                "reason": "",
                "selector_version_id": entry_version,
                "trader_type": trader_key,
                "model_path": entry_model_path,
                "manifest_path": explicit_manifest_path.as_posix(),
                "manifest_version_id": str(manifest.get("version_id") or ""),
                "label_version": str(model_row.get("label_version") or ""),
                "data_knowable_cutoff_date": manifest_date,
                "registry_cutoff_present": bool(registry_date),
            }
        return {
            "status": "blocked",
            "reason": last_reason,
        }

    def set_current(
        self,
        *,
        env_tag: str,
        version_id: str,
        config: Mapping[str, object],
        metadata: Mapping[str, object] | None = None,
    ) -> JsonDict:
        with _selector_registry_write_lock(base_dir=self.base_dir, env_tag=env_tag):
            return self._set_current_unlocked(
                env_tag=env_tag,
                version_id=version_id,
                config=config,
                metadata=metadata,
            )

    def _set_current_unlocked(
        self,
        *,
        env_tag: str,
        version_id: str,
        config: Mapping[str, object],
        metadata: Mapping[str, object] | None = None,
        activation_date: str | None = None,
    ) -> JsonDict:
        data = self._load(env_tag)
        history = data.get("history")
        if not isinstance(history, list):
            history = []
        current = data.get("current")
        if isinstance(current, dict):
            history.append(dict(current))
            if len(history) > 20:
                history = history[-20:]
        next_current: JsonDict = {
            "version_id": str(version_id),
            "config": dict(config or {}),
            "updated_at": datetime.now().isoformat(),
            "metadata": dict(metadata or {}),
        }
        if activation_date is not None:
            try:
                next_current["activation_date"] = date.fromisoformat(
                    str(activation_date).strip()
                ).isoformat()
            except ValueError as exc:
                raise ValueError("invalid_selector_activation_date") from exc
        data["current"] = next_current
        data["history"] = history
        self._save(env_tag, data)
        return next_current

    def adopt_lgbm_ranker_manifest(
        self,
        *,
        env_tag: str,
        manifest: Mapping[str, object],
        manifest_path: str | None = None,
        version_id: str | None = None,
        note: str | None = None,
        target_trader_types: list[str] | tuple[str, ...] | None = None,
        activation_date: str | None = None,
    ) -> JsonDict:
        with _selector_registry_write_lock(base_dir=self.base_dir, env_tag=env_tag):
            return self._adopt_lgbm_ranker_manifest_unlocked(
                env_tag=env_tag,
                manifest=manifest,
                manifest_path=manifest_path,
                version_id=version_id,
                note=note,
                target_trader_types=target_trader_types,
                activation_date=activation_date,
            )

    def _adopt_lgbm_ranker_manifest_unlocked(
        self,
        *,
        env_tag: str,
        manifest: Mapping[str, object],
        manifest_path: str | None = None,
        version_id: str | None = None,
        note: str | None = None,
        target_trader_types: list[str] | tuple[str, ...] | None = None,
        activation_date: str | None = None,
    ) -> JsonDict:
        if not isinstance(manifest, dict):
            raise ValueError("invalid_manifest")
        _validate_formal_adopt_manifest(manifest)
        raw_models = manifest.get("models")
        if not isinstance(raw_models, list):
            raise ValueError("invalid_manifest:no_models")

        target_traders = {str(item or "").strip().lower() for item in list(target_trader_types or []) if str(item or "").strip()}
        unknown_targets = sorted(target_traders.difference({str(item) for item in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}))
        if unknown_targets:
            raise ValueError(f"invalid_target_trader_types:{','.join(unknown_targets)}")
        current = self.get_current(env_tag) or {}
        current_config = _as_dict(current.get("config"))
        current_metadata = _as_dict(current.get("metadata"))

        manifest_feature_set_version = str(manifest.get("feature_set_version") or "").strip()
        training_parameter_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
        manifest_price_semantics = str(manifest.get("price_adjustment_semantics") or training_parameter_snapshot.get("price_adjustment_semantics") or "raw_ohlcv_v1").strip()
        is_adjusted_candidate = manifest_feature_set_version == STOCK_SELECTION_LGBM_ADJUSTED_PRICE_FEATURE_SET_VERSION
        if is_adjusted_candidate and manifest_price_semantics != STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR:
            raise ValueError("adjusted_price_manifest_missing_price_adjustment_semantics")
        manifest_price_input_identity = _as_dict(manifest.get("price_input_identity"))
        if is_adjusted_candidate and not str(manifest_price_input_identity.get("identity_scope") or "").strip():
            raise ValueError("adjusted_price_manifest_missing_price_input_identity")

        adopted_paths: dict[str, str] = {}
        label_version_by_trader: dict[str, str] = {}
        market_env_model_version_ids: dict[str, str] = {}
        price_input_identity_by_trader: dict[str, JsonDict] = {}
        for item in raw_models:
            if not isinstance(item, dict):
                continue
            if not bool(item.get("success")):
                continue
            trader_type = str(item.get("trader_type") or "").strip().lower()
            model_path = str(item.get("model_path") or "").strip()
            if not trader_type or not model_path:
                continue
            adopted_paths[trader_type] = model_path
            label_version = str(item.get("label_version") or "").strip()
            if label_version:
                label_version_by_trader[trader_type] = label_version
            feature_cols = [str(value) for value in _as_list(item.get("effective_feature_cols"))]
            uses_market_env = any(value.startswith("market_env_") for value in feature_cols)
            market_env_model_version_id = str(item.get("market_env_model_version_id") or "").strip()
            if uses_market_env and not market_env_model_version_id:
                raise ValueError(f"manifest_model_missing_market_env_binding:{trader_type}")
            if market_env_model_version_id:
                market_env_model_version_ids[trader_type] = market_env_model_version_id
            if is_adjusted_candidate:
                item_semantics = str(item.get("price_adjustment_semantics") or manifest_price_semantics).strip()
                if item_semantics != STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR:
                    raise ValueError(f"adjusted_price_manifest_model_semantics_mismatch:{trader_type}")
                artifact_path = _resolve_path_from_base(base_dir=self.base_dir, raw=model_path)
                if artifact_path is None or not artifact_path.exists() or not artifact_path.is_file():
                    raise ValueError(f"adjusted_price_manifest_model_artifact_missing:{trader_type}")
                try:
                    artifact_payload = pickle.loads(artifact_path.read_bytes())
                except (OSError, EOFError, pickle.UnpicklingError, ValueError, TypeError) as exc:
                    raise ValueError(f"adjusted_price_manifest_model_artifact_unreadable:{trader_type}") from exc
                if not isinstance(artifact_payload, dict):
                    raise ValueError(f"adjusted_price_manifest_model_artifact_invalid:{trader_type}")
                artifact_semantics = str(
                    artifact_payload.get("price_adjustment_semantics") or _as_dict(artifact_payload.get("training_parameter_snapshot")).get("price_adjustment_semantics") or ""
                ).strip()
                if artifact_semantics != STOCK_SELECTION_PRICE_ADJUSTMENT_EXACT_ADJ_FACTOR:
                    raise ValueError(f"adjusted_price_manifest_model_artifact_semantics_mismatch:{trader_type}")
                artifact_price_input_identity = _as_dict(artifact_payload.get("price_input_identity"))
                if not str(artifact_price_input_identity.get("identity_scope") or "").strip():
                    raise ValueError(f"adjusted_price_manifest_model_artifact_price_input_identity_missing:{trader_type}")
                item_price_input_identity = _as_dict(item.get("price_input_identity"))
                if not str(item_price_input_identity.get("identity_scope") or "").strip():
                    raise ValueError(f"adjusted_price_manifest_model_price_input_identity_missing:{trader_type}")
                if item_price_input_identity != artifact_price_input_identity:
                    raise ValueError(f"adjusted_price_manifest_model_price_input_identity_mismatch:{trader_type}")
                price_input_identity_by_trader[trader_type] = dict(item_price_input_identity)
            else:
                item_price_input_identity = _as_dict(item.get("price_input_identity"))
                if item_price_input_identity:
                    price_input_identity_by_trader[trader_type] = dict(item_price_input_identity)

        candidate_adopted_paths = dict(adopted_paths)
        if not candidate_adopted_paths:
            raise ValueError("invalid_manifest:no_successful_model_paths")
        if target_traders:
            missing_targets = sorted(target_traders.difference(set(candidate_adopted_paths.keys())))
            if missing_targets:
                raise ValueError(f"targeted_adopt_manifest_missing_trader_models:{','.join(missing_targets)}")

            current_paths = _as_dict(current_config.get("lgbm_ranker_model_paths"))
            current_market_env_ids = _as_dict(current_config.get("lgbm_ranker_market_env_model_version_ids"))
            current_labels = _as_dict(current_metadata.get("label_version_by_trader"))
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                trader_key = str(trader_type)
                if trader_key in target_traders:
                    continue
                current_path = str(current_paths.get(trader_key) or "").strip()
                if current_path:
                    adopted_paths[trader_key] = current_path
                current_label = str(current_labels.get(trader_key) or "").strip()
                if current_label:
                    label_version_by_trader[trader_key] = current_label
                current_market_env_id = str(current_market_env_ids.get(trader_key) or "").strip()
                if current_market_env_id:
                    market_env_model_version_ids[trader_key] = current_market_env_id
                current_price_identity = _as_dict(_as_dict(current_metadata.get("price_input_identity_by_trader")).get(trader_key))
                if current_price_identity:
                    price_input_identity_by_trader[trader_key] = current_price_identity

        raw_feature_scope_by_trader = manifest.get("feature_scope_by_trader")
        feature_scope_by_trader: dict[str, str] = {}
        if isinstance(raw_feature_scope_by_trader, dict):
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                feature_scope_by_trader[str(trader_type)] = str(raw_feature_scope_by_trader.get(trader_type) or "").strip() or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
        else:
            feature_scope_by_trader = {str(trader_type): STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES}
        if target_traders:
            current_scopes = _as_dict(current_metadata.get("feature_scope_by_trader"))
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                trader_key = str(trader_type)
                if trader_key in target_traders:
                    continue
                feature_scope_by_trader[trader_key] = str(current_scopes.get(trader_key) or "").strip() or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID

        raw_feature_scope_signature_by_trader = manifest.get("feature_scope_signature_by_trader")
        feature_scope_signature_by_trader: dict[str, str] = {}
        if isinstance(raw_feature_scope_signature_by_trader, dict):
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                feature_scope_signature_by_trader[str(trader_type)] = str(raw_feature_scope_signature_by_trader.get(trader_type) or "").strip() or str(
                    feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                )
        else:
            feature_scope_signature_by_trader = {
                str(trader_type): str(feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID) for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            }
        if target_traders:
            current_signatures = _as_dict(current_metadata.get("feature_scope_signature_by_trader"))
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                trader_key = str(trader_type)
                if trader_key in target_traders:
                    continue
                feature_scope_signature_by_trader[trader_key] = str(current_signatures.get(trader_key) or "").strip() or str(
                    feature_scope_by_trader.get(trader_key) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                )

        raw_scope_evidence_run_ids = manifest.get("scope_evidence_run_ids")
        scope_evidence_run_ids = [str(item).strip() for item in list(raw_scope_evidence_run_ids or []) if str(item).strip()] if isinstance(raw_scope_evidence_run_ids, list) else []
        scope_decision_note = str(manifest.get("scope_decision_note") or "").strip()
        if not scope_decision_note:
            scope_decision_note = "compat_default_shared_scope_all_traders"

        resolved_version_id = str(version_id or manifest.get("version_id") or f"lgbm_ranker__{str(manifest.get('as_of_date') or 'unknown')}__{str(manifest.get('job_id') or 'manual')}")
        config = {
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_paths": dict(adopted_paths),
            "lgbm_ranker_market_env_model_version_ids": dict(market_env_model_version_ids),
            "lgbm_ranker_feature_set_version": manifest_feature_set_version,
            "lgbm_ranker_price_adjustment_semantics": manifest_price_semantics,
        }
        lineage_manifest = dict(manifest)
        lineage_manifest["price_input_identity_by_trader"] = dict(price_input_identity_by_trader)
        per_trader_lineage = _resolve_per_trader_lineage(
            current_metadata=current_metadata,
            manifest=lineage_manifest,
            manifest_path=manifest_path,
            target_traders=target_traders,
        )
        feature_set_version_by_trader = _as_dict(per_trader_lineage.get("feature_set_version_by_trader"))
        price_adjustment_semantics_by_trader = _as_dict(per_trader_lineage.get("price_adjustment_semantics_by_trader"))
        effective_price_input_identity_by_trader = _as_dict(per_trader_lineage.get("price_input_identity_by_trader"))
        effective_feature_set_version = str(_uniform_per_trader_lineage_value(feature_set_version_by_trader))
        effective_price_adjustment_semantics = str(_uniform_per_trader_lineage_value(price_adjustment_semantics_by_trader))
        uniform_price_input_identity = _uniform_per_trader_lineage_value(effective_price_input_identity_by_trader)
        effective_price_input_identity = dict(uniform_price_input_identity) if isinstance(uniform_price_input_identity, dict) else {"status": _MIXED_BY_TRADER}
        config["lgbm_ranker_feature_set_version"] = effective_feature_set_version
        config["lgbm_ranker_feature_set_version_by_trader"] = dict(feature_set_version_by_trader)
        config["lgbm_ranker_price_adjustment_semantics"] = effective_price_adjustment_semantics
        config["lgbm_ranker_price_adjustment_semantics_by_trader"] = dict(price_adjustment_semantics_by_trader)
        selector_matrix_metadata = _build_selector_model_matrix_metadata(
            model_paths_by_trader=adopted_paths,
            feature_scope_by_trader=feature_scope_by_trader,
            feature_scope_signature_by_trader=feature_scope_signature_by_trader,
            label_version_by_trader=label_version_by_trader,
            training_profile_id=str(manifest.get("training_profile_id") or ""),
            feature_set_version=effective_feature_set_version,
            feature_set_version_by_trader=feature_set_version_by_trader,
            price_adjustment_semantics=effective_price_adjustment_semantics,
            price_adjustment_semantics_by_trader=price_adjustment_semantics_by_trader,
            label_family_version=str(manifest.get("label_family_version") or ""),
            training_profile_id_by_trader=_as_dict(per_trader_lineage.get("training_profile_id_by_trader")),
            train_window_months_by_trader=_as_dict(per_trader_lineage.get("train_window_months_by_trader")),
            manifest_path_by_trader=_as_dict(per_trader_lineage.get("manifest_path_by_trader")),
            manifest_as_of_date_by_trader=_as_dict(per_trader_lineage.get("manifest_as_of_date_by_trader")),
            target_traders=target_traders,
        )
        selector_explanation_metadata = _build_selector_explanation_metadata(
            base_dir=self.base_dir,
            manifest=manifest,
            model_paths_by_trader=adopted_paths,
            feature_scope_by_trader=feature_scope_by_trader,
            feature_scope_signature_by_trader=feature_scope_signature_by_trader,
            current_metadata=current_metadata,
        )
        training_parameter_snapshot = _as_dict(manifest.get("training_parameter_snapshot"))
        universe_policy = _as_dict(manifest.get("universe_policy"))
        if not universe_policy:
            universe_policy = {"policy_id": "all_tradable_v1", "thresholds": {}}
        metadata = {
            "selector_engine": "lgbm_ranker",
            "manifest_path": str(manifest_path or ""),
            "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
            "manifest_timestamp": str(manifest.get("timestamp") or manifest.get("generated_at") or ""),
            "design_version": str(manifest.get("design_version") or ""),
            "feature_set_version": effective_feature_set_version,
            "feature_set_version_by_trader": dict(feature_set_version_by_trader),
            "price_adjustment_semantics": effective_price_adjustment_semantics,
            "price_adjustment_semantics_by_trader": dict(price_adjustment_semantics_by_trader),
            "price_input_identity": effective_price_input_identity,
            "price_input_identity_by_trader": dict(effective_price_input_identity_by_trader),
            "price_adjustment_coverage_by_trader": _as_dict(manifest.get("price_adjustment_coverage_by_trader")),
            "label_family_version": str(manifest.get("label_family_version") or ""),
            "training_profile_id": str(manifest.get("training_profile_id") or ""),
            "training_profile_id_by_trader": _as_dict(per_trader_lineage.get("training_profile_id_by_trader")),
            "universe_policy": dict(universe_policy),
            "train_window_months": training_parameter_snapshot.get("train_window_months", manifest.get("train_window_months")),
            "train_window_months_by_trader": _as_dict(per_trader_lineage.get("train_window_months_by_trader")),
            "manifest_path_by_trader": _as_dict(per_trader_lineage.get("manifest_path_by_trader")),
            "manifest_as_of_date_by_trader": _as_dict(per_trader_lineage.get("manifest_as_of_date_by_trader")),
            "sample_time_decay_enabled": bool(training_parameter_snapshot.get("sample_time_decay_enabled", manifest.get("sample_time_decay_enabled", False))),
            "market_state_weight_enabled": bool(training_parameter_snapshot.get("market_state_weight_enabled", manifest.get("market_state_weight_enabled", False))),
            "market_env_model_version_id_by_trader": dict(market_env_model_version_ids),
            "split_protocol": str(training_parameter_snapshot.get("split_protocol", manifest.get("split_protocol", "")) or ""),
            "deployment_split_role": str(training_parameter_snapshot.get("deployment_split_role", manifest.get("deployment_split_role", "")) or ""),
            "label_version_by_trader": dict(label_version_by_trader),
            "feature_scope_by_trader": dict(feature_scope_by_trader),
            "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
            "shared_selector_base": _as_dict(selector_matrix_metadata.get("shared_selector_base")),
            "per_trader_overrides": _as_dict(selector_matrix_metadata.get("per_trader_overrides")),
            "selector_model_matrix_by_trader": _as_dict(selector_matrix_metadata.get("selector_model_matrix_by_trader")),
            "feature_scope_details_by_trader": _as_dict(selector_explanation_metadata.get("feature_scope_details_by_trader")),
            "effective_feature_cols_by_trader": _as_dict(selector_explanation_metadata.get("effective_feature_cols_by_trader")),
            "targeted_adopt_trader_types": sorted(target_traders),
            "scope_evidence_run_ids": list(scope_evidence_run_ids),
            "scope_decision_note": str(scope_decision_note),
            "note": str(note or ""),
        }
        metadata.update(
            _resolve_style_fit_shadow_metadata(
                manifest=manifest,
                selector_version_id=resolved_version_id,
            )
        )
        current_shadow = _extract_valid_style_fit_shadow_metadata(current_metadata)
        if current_shadow and str(metadata.get("style_fit_shadow_artifact_path") or "").strip() == _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH:
            metadata.update(
                {
                    **dict(current_shadow),
                    "style_fit_shadow_status": "stale_previous_version_kept",
                }
            )
        return self._set_current_unlocked(
            env_tag=env_tag,
            version_id=resolved_version_id,
            config=config,
            metadata=metadata,
            activation_date=(
                str(activation_date).strip()
                if activation_date is not None
                else datetime.now(tz=_SELECTOR_ACTIVATION_TIMEZONE).date().isoformat()
            ),
        )


@cache
def _get_default_stock_selector_config_registry() -> StockSelectorConfigRegistry:
    return StockSelectorConfigRegistry()


def get_stock_selector_config_registry(*, bootstrap: bool = False) -> StockSelectorConfigRegistry:
    registry = _get_default_stock_selector_config_registry()
    if bootstrap:
        registry.ensure_bootstrap_defaults(env_tag="global")
    return registry


def load_effective_stock_selector_config(
    base_config: Mapping[str, object], *, env_tag: str | None = None, bootstrap: bool = True,
) -> tuple[JsonDict, str | None]:
    reg = get_stock_selector_config_registry(bootstrap=bootstrap)
    tag = str(env_tag or "global")
    if bootstrap:
        reg.ensure_bootstrap_defaults(env_tag=tag)
    current = reg.get_current(tag) or {}
    version_id = current.get("version_id")
    cfg = dict(base_config) if isinstance(base_config, Mapping) else {}
    current_cfg = current.get("config")
    if isinstance(current_cfg, dict):
        cfg.update(current_cfg)
    return cfg, (str(version_id) if version_id else None)


def resolve_current_stock_selector_activation(*, env_tag: str = "global") -> JsonDict:
    """Resolve the causal availability boundary without mutating the registry."""
    return get_stock_selector_config_registry(bootstrap=False).resolve_current_activation(
        env_tag=str(env_tag or "global")
    )


__all__ = [
    "StockSelectorConfigRegistry",
    "get_stock_selector_config_registry",
    "load_effective_stock_selector_config",
    "resolve_current_stock_selector_activation",
]
