"""StockSelector 配置版本注册表（最小实现）。

该注册表用于选择器配置的渐进治理：按 env_tag 管理“当前生产版本”。
"""

from __future__ import annotations

import json
import os
from typing import Any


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
        with open(path, "r", encoding="utf-8") as f:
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
            data["current"] = {"version_id": "baseline", "config": {}}
        self._save(env_tag, data)

    def get_current(self, env_tag: str) -> dict[str, Any] | None:
        data = self._load(env_tag)
        current = data.get("current")
        return current if isinstance(current, dict) else None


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
