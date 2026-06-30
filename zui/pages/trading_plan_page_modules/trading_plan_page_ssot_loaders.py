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
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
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


def _load_stock_selection_snapshot_for_date(as_of_date: str) -> dict[str, Any] | None:
    """按指定日期读取 stock_selection_by_trader 快照（只读）。"""
    date_text = str(as_of_date or "").strip()
    if not date_text:
        return None
    path = Path("runtime_data") / "stock_selection_history" / f"{date_text}_stock_selection_by_trader.json"
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _load_trade_gate_pre_execution_snapshot() -> dict[str, Any] | None:
    """Read latest TradeGate pre-execution snapshot (facts-only)."""
    path = Path("runtime_data") / "trade_gate_pre_execution.json"
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _load_review_artifact_snapshot(
    *,
    file_name: str,
    history_dir_name: str,
    as_of_date: str | None = None,
) -> dict[str, Any] | None:
    review_root = Path("runtime_data") / "review"
    if as_of_date:
        hist_dir = review_root / history_dir_name
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _try_read_json_dict(latest)
            if obj is not None:
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = review_root / file_name
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _load_review_memory_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="review_memory_last.json",
        history_dir_name="review_memory_history",
        as_of_date=as_of_date,
    )


def _load_strategy_quality_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_review_artifact_snapshot(
        file_name="strategy_quality_last.json",
        history_dir_name="strategy_quality_history",
        as_of_date=as_of_date,
    )


def _load_runtime_artifact_snapshot(
    *,
    file_name: str,
    history_dir_name: str,
    as_of_date: str | None = None,
) -> dict[str, Any] | None:
    runtime_root = Path("runtime_data")
    if as_of_date:
        hist_dir = runtime_root / history_dir_name
        candidates = sorted(hist_dir.glob(f"{str(as_of_date)}__*.json")) if hist_dir.exists() else []
        if candidates:
            latest = candidates[-1]
            obj = _try_read_json_dict(latest)
            if obj is not None:
                obj["_snapshot_path"] = str(latest.as_posix())
                return obj
    path = runtime_root / file_name
    obj = _try_read_json_dict(path)
    if obj is not None:
        obj["_snapshot_path"] = str(path.as_posix())
    return obj


def _load_distribution_plan_adjustment_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_runtime_artifact_snapshot(
        file_name="distribution_plan_adjustment_last.json",
        history_dir_name="distribution_plan_adjustment_history",
        as_of_date=as_of_date,
    )


def _load_distribution_t_track_formal_pre_review_snapshot(*, as_of_date: str | None = None) -> dict[str, Any] | None:
    return _load_runtime_artifact_snapshot(
        file_name="research/distribution_t_track/distribution_t_track_formal_pre_review_last.json",
        history_dir_name="research/distribution_t_track/distribution_t_track_formal_pre_review_history",
        as_of_date=as_of_date,
    )
