"""
文件路径：zui/pages/stock_selection_info_loaders.py
文件名：stock_selection_info_loaders.py
文件职责：承接选股信息页所需的只读运行态事实读取 helper，避免页面之间通过 system_overview_page 私有函数互相依赖。
"""

from __future__ import annotations

import json
from pathlib import Path

JsonDict = dict[str, object]


def _as_json_dict(value: object) -> JsonDict:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def try_read_json_dict(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return _as_json_dict(obj) if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def load_latest_stock_selection_snapshot() -> JsonDict | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    root = Path("runtime_data") / "stock_selection_history"
    if not root.exists():
        return None
    files = sorted([p for p in root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return None
    latest = files[-1]
    obj = try_read_json_dict(latest)
    if obj is not None:
        obj["_snapshot_path"] = str(latest.as_posix())
    return obj


def load_stock_selector_base_config() -> JsonDict:
    """读取 StockSelector 基础配置（SSOT：config/config.json）。"""
    path = Path("config") / "config.json"
    try:
        if not path.exists():
            return {}
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        blk = raw.get("stock_selector")
        return _as_json_dict(blk)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return {}


def load_stock_selector_registry(*, env_tag: str = "global") -> JsonDict:
    """读取 StockSelector 配置版本注册表（runtime SSOT）。"""
    safe = str(env_tag or "global").replace("/", "_")
    path = Path("runtime_data") / f"stock_selector_registry__{safe}.json"
    try:
        obj = try_read_json_dict(path)
        return obj if isinstance(obj, dict) else {}
    except (OSError, RuntimeError, TypeError, ValueError):
        return {}


def resolve_effective_stock_selector_config(*, env_tag: str = "global") -> JsonDict:
    """base_config + current.config（overlay）合成 effective_config（只读展示）。"""
    base = load_stock_selector_base_config()
    reg = load_stock_selector_registry(env_tag=env_tag)
    current_raw = reg.get("current")
    current = _as_json_dict(current_raw)
    overlay_raw = current.get("config")
    overlay = _as_json_dict(overlay_raw)

    eff = dict(base)
    eff.update(overlay)
    eff["_env_tag"] = str(env_tag)
    eff["_version_id"] = str(current.get("version_id") or "lgbm_ranker_formal_default")
    return eff
