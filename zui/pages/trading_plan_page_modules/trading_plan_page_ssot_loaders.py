"""
文件路径：zui/pages/trading_plan_page_modules/trading_plan_page_ssot_loaders.py
文件名：trading_plan_page_ssot_loaders.py
文件职责：
- TradingPlanPage 的 SSOT 读取辅助函数（只读），用于 UI 展示与证据回放；
- 从 zui/pages/trading_plan_page.py 拆分，保持行为不变，降低主文件体积。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def _try_read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _load_latest_stock_selection_snapshot() -> dict[str, Any] | None:
    """读取最近一次 stock_selection_by_trader 的落盘事实（只读）。"""
    root = Path("runtime_data") / "stock_selection_history"
    if not root.exists():
        return None
    files = sorted([p for p in root.glob("*_stock_selection_by_trader.json") if p.is_file()])
    if not files:
        return None
    latest = files[-1]
    obj = _try_read_json_dict(latest)
    if obj is not None:
        obj["_snapshot_path"] = str(latest.as_posix())
    return obj


def _load_trade_gate_pre_execution_snapshot() -> dict[str, Any] | None:
    """Read latest TradeGate pre-execution snapshot (facts-only)."""
    path = Path("runtime_data") / "trade_gate_pre_execution.json"
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj
