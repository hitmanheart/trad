"""
文件路径：zservices/trading/candidate_generation_config/index_service.py
文件名：index_service.py
文件职责：
- 作为 CandidateGeneration 配置 registry 子域的 canonical 入口；
- 承接配置版本 registry、bootstrap 与 per-trader merge helper；
- 不改变 CandidateGeneration 正式候选生成、治理决策或产物路径语义。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache

DEFAULT_CANDIDATE_GENERATION_VERSION_ID = "cg_fix_fengge1_v1"
JsonDict = dict[str, object]


def _json_dict(raw: object) -> JsonDict:
    if not isinstance(raw, Mapping):
        return {}
    return {str(key): value for key, value in raw.items()}


@dataclass(frozen=True)
class CandidateGenerationConfigVersion:
    version_id: str
    config: JsonDict


class CandidateGenerationConfigRegistry:
    def __init__(self, *, base_dir: str = "runtime_data") -> None:
        self.base_dir = str(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _get_registry_path(self, env_tag: str) -> str:
        safe = (env_tag or "global").replace("/", "_")
        return os.path.join(self.base_dir, f"candidate_generation_registry__{safe}.json")

    def _load(self, env_tag: str) -> JsonDict:
        path = self._get_registry_path(env_tag)
        if not os.path.exists(path):
            return {}
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return _json_dict(data)

    def _save(self, env_tag: str, data: JsonDict) -> None:
        path = self._get_registry_path(env_tag)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
        data = self._load(env_tag)
        if "current" not in data:
            data["current"] = {"version_id": DEFAULT_CANDIDATE_GENERATION_VERSION_ID, "config": {}}
        if "challenger" not in data:
            data["challenger"] = {"version_id": "challenger", "config": {}}
        self._save(env_tag, data)

    def get_current(self, env_tag: str) -> JsonDict | None:
        data = self._load(env_tag)
        current = _json_dict(data.get("current"))
        return current or None

    def get_challenger(self, env_tag: str) -> JsonDict | None:
        data = self._load(env_tag)
        challenger = _json_dict(data.get("challenger"))
        return challenger or None


@cache
def _get_default_candidate_generation_config_registry() -> CandidateGenerationConfigRegistry:
    return CandidateGenerationConfigRegistry()


def get_candidate_generation_config_registry(*, bootstrap: bool = False) -> CandidateGenerationConfigRegistry:
    registry = _get_default_candidate_generation_config_registry()
    if bootstrap:
        registry.ensure_bootstrap_defaults(env_tag="global")
    return registry


def load_effective_candidate_generation_config(
    base_config: Mapping[str, object], *, env_tag: str
) -> tuple[JsonDict, str | None]:
    reg = get_candidate_generation_config_registry(bootstrap=True)
    reg.ensure_bootstrap_defaults(env_tag=str(env_tag))
    current = reg.get_current(str(env_tag)) or {}
    version_id = current.get("version_id")
    cfg = _json_dict(base_config)
    current_cfg = current.get("config")
    cfg.update(_json_dict(current_cfg))
    return cfg, (str(version_id) if version_id else None)


def resolve_candidate_generation_config_for_trader(
    config: Mapping[str, object], *, trader_type: str
) -> JsonDict:
    """把 CandidateGeneration 的全局 config 解析为某个 trader_type 的有效配置。"""
    base = _json_dict(config)
    per_trader = base.get("per_trader")
    if not isinstance(per_trader, dict):
        return base

    merged = dict(base)
    default_cfg = per_trader.get("default")
    merged.update(_json_dict(default_cfg))

    tt = str(trader_type).lower()
    tt_cfg = per_trader.get(tt)
    merged.update(_json_dict(tt_cfg))

    return merged


__all__ = [
    "DEFAULT_CANDIDATE_GENERATION_VERSION_ID",
    "CandidateGenerationConfigRegistry",
    "CandidateGenerationConfigVersion",
    "get_candidate_generation_config_registry",
    "load_effective_candidate_generation_config",
    "resolve_candidate_generation_config_for_trader",
]
