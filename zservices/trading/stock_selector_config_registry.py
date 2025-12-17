"""StockSelector 配置版本注册表（最小实现）。"""

from __future__ import annotations

from typing import Any


def load_effective_stock_selector_config(
    base_config: dict[str, Any] | None,
    *,
    env_tag: str | None = None,
) -> tuple[dict[str, Any], str | None]:
    _ = env_tag
    return dict(base_config or {}), None


__all__ = ["load_effective_stock_selector_config"]
