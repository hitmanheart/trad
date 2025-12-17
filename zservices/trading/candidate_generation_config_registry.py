"""Candidate Generation 配置版本注册表（最小实现）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from threading import Lock
from typing import Any


@dataclass
class CandidateGenerationConfigRegistry:
    _production_by_env: dict[str, dict[str, Any]] = field(default_factory=dict)
    _challenger_by_env: dict[str, dict[str, Any]] = field(default_factory=dict)

    def ensure_bootstrap_defaults(self, *, env_tag: str) -> None:
        key = str(env_tag or "global")
        self._production_by_env.setdefault(key, {"version_id": None, "config": {}})

    def get_challenger(self, env_tag: str) -> dict[str, Any] | None:
        return self._challenger_by_env.get(str(env_tag or "global"))


_REGISTRY: CandidateGenerationConfigRegistry | None = None
_LOCK = Lock()


def get_candidate_generation_config_registry(*, bootstrap: bool = False) -> CandidateGenerationConfigRegistry:
    global _REGISTRY
    if _REGISTRY is None:
        with _LOCK:
            if _REGISTRY is None:
                _REGISTRY = CandidateGenerationConfigRegistry()
    if bootstrap:
        _REGISTRY.ensure_bootstrap_defaults(env_tag="global")
    return _REGISTRY


def load_effective_candidate_generation_config(
    base_config: dict[str, Any],
    *,
    env_tag: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    registry = get_candidate_generation_config_registry()
    registry.ensure_bootstrap_defaults(env_tag=str(env_tag or "global"))
    production = registry._production_by_env.get(str(env_tag or "global")) or {}
    prod_cfg = production.get("config") if isinstance(production.get("config"), dict) else {}
    merged = {**dict(base_config or {}), **dict(prod_cfg or {})}
    return merged, production.get("version_id")


__all__ = [
    "CandidateGenerationConfigRegistry",
    "get_candidate_generation_config_registry",
    "load_effective_candidate_generation_config",
]
