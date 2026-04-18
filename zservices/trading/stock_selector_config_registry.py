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
from datetime import datetime
from pathlib import Path
from typing import Any

from share.contracts.model_version_contracts import (
    STOCK_SELECTION_LGBM_DESIGN_VERSION,
    STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES,
    STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID,
    STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID,
)

_STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE = "heuristic"
_STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION = "style_fit_shadow_label_heuristic_v0"
_STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH = "runtime_data/tmp/style_fit_shadow_report_last.json"
_STYLE_FIT_SHADOW_DEFAULT_STATUS = "heuristic_shadow_bound"
_STYLE_FIT_SHADOW_METADATA_KEYS = (
    "style_fit_source_mode",
    "style_fit_shadow_version_id",
    "style_fit_shadow_label_version",
    "style_fit_shadow_artifact_path",
    "style_fit_shadow_trained_at",
    "style_fit_shadow_status",
    "style_fit_shadow_refreshed_at",
)


def _resolve_style_fit_shadow_metadata(*, manifest: dict[str, Any], selector_version_id: str) -> dict[str, str]:
    source_mode = str(manifest.get("style_fit_source_mode") or _STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE).strip() or _STYLE_FIT_SHADOW_DEFAULT_SOURCE_MODE
    fallback_now = datetime.now().isoformat()
    trained_at = str(
        manifest.get("style_fit_shadow_trained_at")
        or manifest.get("timestamp")
        or manifest.get("generated_at")
        or fallback_now
    ).strip()
    refreshed_at = str(manifest.get("style_fit_shadow_refreshed_at") or trained_at).strip()
    return {
        "style_fit_source_mode": str(source_mode),
        "style_fit_shadow_version_id": str(
            manifest.get("style_fit_shadow_version_id")
            or f"{source_mode}_shadow::{selector_version_id}"
        ).strip(),
        "style_fit_shadow_label_version": str(
            manifest.get("style_fit_shadow_label_version") or _STYLE_FIT_SHADOW_DEFAULT_LABEL_VERSION
        ).strip(),
        "style_fit_shadow_artifact_path": str(
            manifest.get("style_fit_shadow_artifact_path") or _STYLE_FIT_SHADOW_DEFAULT_ARTIFACT_PATH
        ).strip(),
        "style_fit_shadow_trained_at": str(trained_at),
        "style_fit_shadow_status": str(
            manifest.get("style_fit_shadow_status") or _STYLE_FIT_SHADOW_DEFAULT_STATUS
        ).strip(),
        "style_fit_shadow_refreshed_at": str(refreshed_at),
    }


def _read_json_dict(path: Path) -> dict[str, Any]:
    try:
        if not path.exists() or not path.is_file():
            return {}
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return payload if isinstance(payload, dict) else {}


def _style_fit_shadow_metadata_complete(metadata: dict[str, Any]) -> bool:
    return all(str(metadata.get(key) or "").strip() for key in _STYLE_FIT_SHADOW_METADATA_KEYS)


def _resolve_current_style_fit_shadow_metadata(current: dict[str, Any]) -> dict[str, str]:
    metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
    seed: dict[str, Any] = {}
    manifest_path = str(metadata.get("manifest_path") or "").strip()
    if manifest_path:
        seed.update(_read_json_dict(Path(manifest_path)))
    seed.update(dict(metadata))
    selector_version_id = str(current.get("version_id") or seed.get("version_id") or "unknown_selector").strip()
    return _resolve_style_fit_shadow_metadata(
        manifest=seed,
        selector_version_id=selector_version_id or "unknown_selector",
    )


class StockSelectorConfigRegistry:
    def __init__(self, *, base_dir: str = "runtime_data") -> None:
        self.base_dir = str(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _get_registry_path(self, env_tag: str) -> str:
        safe = (env_tag or "global").replace("/", "_")
        return os.path.join(self.base_dir, f"stock_selector_registry__{safe}.json")

    def _load(self, env_tag: str) -> dict[str, Any]:
        path = self._get_registry_path(env_tag)
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}

    def _save(self, env_tag: str, data: dict[str, Any]) -> None:
        path = self._get_registry_path(env_tag)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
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
                    "note": "bootstrap_default_formal_lgbm_18m",
                },
            }
            changed = True
        current = data.get("current")
        if isinstance(current, dict):
            metadata = current.get("metadata") if isinstance(current.get("metadata"), dict) else {}
            if not _style_fit_shadow_metadata_complete(metadata):
                current["metadata"] = {
                    **dict(metadata),
                    **_resolve_current_style_fit_shadow_metadata(current),
                }
                data["current"] = current
                changed = True
        if changed:
            self._save(env_tag, data)

    def get_current(self, env_tag: str) -> dict[str, Any] | None:
        data = self._load(env_tag)
        current = data.get("current")
        return current if isinstance(current, dict) else None

    def get_history(self, env_tag: str) -> list[dict[str, Any]]:
        data = self._load(env_tag)
        history = data.get("history")
        if not isinstance(history, list):
            return []
        return [dict(item) for item in history if isinstance(item, dict)]

    def set_current(
        self,
        *,
        env_tag: str,
        version_id: str,
        config: dict[str, Any],
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data = self._load(env_tag)
        history = data.get("history")
        if not isinstance(history, list):
            history = []
        current = data.get("current")
        if isinstance(current, dict):
            history.append(dict(current))
            if len(history) > 20:
                history = history[-20:]
        next_current = {
            "version_id": str(version_id),
            "config": dict(config or {}),
            "updated_at": datetime.now().isoformat(),
            "metadata": dict(metadata or {}),
        }
        data["current"] = next_current
        data["history"] = history
        self._save(env_tag, data)
        return next_current

    def adopt_lgbm_ranker_manifest(
        self,
        *,
        env_tag: str,
        manifest: dict[str, Any],
        manifest_path: str | None = None,
        version_id: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(manifest, dict):
            raise ValueError("invalid_manifest")
        raw_models = manifest.get("models")
        if not isinstance(raw_models, list):
            raise ValueError("invalid_manifest:no_models")

        adopted_paths: dict[str, str] = {}
        label_version_by_trader: dict[str, str] = {}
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

        if not adopted_paths:
            raise ValueError("invalid_manifest:no_successful_model_paths")

        raw_feature_scope_by_trader = manifest.get("feature_scope_by_trader")
        feature_scope_by_trader: dict[str, str] = {}
        if isinstance(raw_feature_scope_by_trader, dict):
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                feature_scope_by_trader[str(trader_type)] = (
                    str(raw_feature_scope_by_trader.get(trader_type) or "").strip()
                    or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                )
        else:
            feature_scope_by_trader = {
                str(trader_type): STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID
                for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            }

        raw_feature_scope_signature_by_trader = manifest.get("feature_scope_signature_by_trader")
        feature_scope_signature_by_trader: dict[str, str] = {}
        if isinstance(raw_feature_scope_signature_by_trader, dict):
            for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES:
                feature_scope_signature_by_trader[str(trader_type)] = (
                    str(raw_feature_scope_signature_by_trader.get(trader_type) or "").strip()
                    or str(feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
                )
        else:
            feature_scope_signature_by_trader = {
                str(trader_type): str(feature_scope_by_trader.get(trader_type) or STOCK_SELECTION_LGBM_SHARED_FEATURE_SCOPE_ID)
                for trader_type in STOCK_SELECTION_LGBM_FORMAL_TRADER_TYPES
            }

        raw_scope_evidence_run_ids = manifest.get("scope_evidence_run_ids")
        scope_evidence_run_ids = [
            str(item).strip()
            for item in list(raw_scope_evidence_run_ids or [])
            if str(item).strip()
        ] if isinstance(raw_scope_evidence_run_ids, list) else []
        scope_decision_note = str(manifest.get("scope_decision_note") or "").strip()
        if not scope_decision_note:
            scope_decision_note = "compat_default_shared_scope_all_traders"

        resolved_version_id = str(
            version_id
            or manifest.get("version_id")
            or f"lgbm_ranker__{str(manifest.get('as_of_date') or 'unknown')}__{str(manifest.get('job_id') or 'manual')}"
        )
        config = {
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_paths": dict(adopted_paths),
        }
        metadata = {
            "selector_engine": "lgbm_ranker",
            "manifest_path": str(manifest_path or ""),
            "manifest_as_of_date": str(manifest.get("as_of_date") or ""),
            "manifest_timestamp": str(manifest.get("timestamp") or manifest.get("generated_at") or ""),
            "design_version": str(manifest.get("design_version") or ""),
            "feature_set_version": str(manifest.get("feature_set_version") or ""),
            "label_family_version": str(manifest.get("label_family_version") or ""),
            "training_profile_id": str(manifest.get("training_profile_id") or ""),
            "train_window_months": manifest.get("train_window_months"),
            "sample_time_decay_enabled": bool(manifest.get("sample_time_decay_enabled", False)),
            "market_state_weight_enabled": bool(manifest.get("market_state_weight_enabled", False)),
            "label_version_by_trader": dict(label_version_by_trader),
            "feature_scope_by_trader": dict(feature_scope_by_trader),
            "feature_scope_signature_by_trader": dict(feature_scope_signature_by_trader),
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
        return self.set_current(
            env_tag=env_tag,
            version_id=resolved_version_id,
            config=config,
            metadata=metadata,
        )


_REGISTRY: StockSelectorConfigRegistry | None = None


def get_stock_selector_config_registry(*, bootstrap: bool = False) -> StockSelectorConfigRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = StockSelectorConfigRegistry()
    if bootstrap:
        _REGISTRY.ensure_bootstrap_defaults(env_tag="global")
    return _REGISTRY


def load_effective_stock_selector_config(
    base_config: dict[str, Any], *, env_tag: str | None = None
) -> tuple[dict[str, Any], str | None]:
    reg = get_stock_selector_config_registry(bootstrap=True)
    tag = str(env_tag or "global")
    reg.ensure_bootstrap_defaults(env_tag=tag)
    current = reg.get_current(tag) or {}
    version_id = current.get("version_id")
    cfg = dict(base_config) if isinstance(base_config, dict) else {}
    current_cfg = current.get("config")
    if isinstance(current_cfg, dict):
        cfg.update(current_cfg)
    return cfg, (str(version_id) if version_id else None)


__all__ = [
    "StockSelectorConfigRegistry",
    "get_stock_selector_config_registry",
    "load_effective_stock_selector_config",
]
