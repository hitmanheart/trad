"""CandidateGeneration 配置版本注册表（最小实现）。

目标：
- 支持 env_tag 维度的 current/challenger 配置切换；
- 让调度器在没有外部存储时也能 bootstrap；
- 以 JSON 文件落盘，便于运维与回放。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

DEFAULT_CANDIDATE_GENERATION_VERSION_ID = "cg_fix_fengge1_v1"


@dataclass(frozen=True)
class CandidateGenerationConfigVersion:
    version_id: str
    config: dict[str, Any]


class CandidateGenerationConfigRegistry:
    def __init__(self, *, base_dir: str = "runtime_data") -> None:
        self.base_dir = str(base_dir)
        os.makedirs(self.base_dir, exist_ok=True)

    def _get_registry_path(self, env_tag: str) -> str:
        safe = (env_tag or "global").replace("/", "_")
        return os.path.join(self.base_dir, f"candidate_generation_registry__{safe}.json")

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
        if "current" not in data:
            data["current"] = {"version_id": DEFAULT_CANDIDATE_GENERATION_VERSION_ID, "config": {}}
        if "challenger" not in data:
            data["challenger"] = {"version_id": "challenger", "config": {}}
        self._save(env_tag, data)

    def get_current(self, env_tag: str) -> dict[str, Any] | None:
        data = self._load(env_tag)
        current = data.get("current")
        return current if isinstance(current, dict) else None

    def get_challenger(self, env_tag: str) -> dict[str, Any] | None:
        data = self._load(env_tag)
        challenger = data.get("challenger")
        return challenger if isinstance(challenger, dict) else None


_REGISTRY: CandidateGenerationConfigRegistry | None = None


def get_candidate_generation_config_registry(
    *, bootstrap: bool = False
) -> CandidateGenerationConfigRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = CandidateGenerationConfigRegistry()
    if bootstrap:
        _REGISTRY.ensure_bootstrap_defaults(env_tag="global")
    return _REGISTRY


def load_effective_candidate_generation_config(
    base_config: dict[str, Any], *, env_tag: str
) -> tuple[dict[str, Any], str | None]:
    reg = get_candidate_generation_config_registry(bootstrap=True)
    reg.ensure_bootstrap_defaults(env_tag=str(env_tag))
    current = reg.get_current(str(env_tag)) or {}
    version_id = current.get("version_id")
    cfg = dict(base_config) if isinstance(base_config, dict) else {}
    current_cfg = current.get("config")
    if isinstance(current_cfg, dict):
        cfg.update(current_cfg)
    return cfg, (str(version_id) if version_id else None)

def resolve_candidate_generation_config_for_trader(
    config: dict[str, Any], *, trader_type: str
) -> dict[str, Any]:
    """把 CandidateGeneration 的全局 config 解析为某个 trader_type 的有效配置。

    约束：
    - 仅做 dict merge，不引入任何默认“假值”；
    - per_trader 允许提供 default 与具体 trader_type 覆盖。
    """
    base = dict(config) if isinstance(config, dict) else {}
    per_trader = base.get("per_trader")
    if not isinstance(per_trader, dict):
        return base

    merged = dict(base)
    default_cfg = per_trader.get("default")
    if isinstance(default_cfg, dict):
        merged.update(default_cfg)

    tt = str(trader_type).lower()
    tt_cfg = per_trader.get(tt)
    if isinstance(tt_cfg, dict):
        merged.update(tt_cfg)

    return merged


__all__ = [
    "DEFAULT_CANDIDATE_GENERATION_VERSION_ID",
    "CandidateGenerationConfigRegistry",
    "CandidateGenerationConfigVersion",
    "get_candidate_generation_config_registry",
    "load_effective_candidate_generation_config",
    "resolve_candidate_generation_config_for_trader",
]
