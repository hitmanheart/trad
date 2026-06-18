"""
文件路径：share/utils/structure_intent_runtime_resolver.py
文件名：structure_intent_runtime_resolver.py
文件职责：统一读取 structure_intent live latest 的 fullscope 运行时产物，并显式阻断会降低业务质量的 legacy/fallback 读法。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_INPUT_ROOT = Path("runtime_data")
FULLSCOPE_RELATIVE_PATH = Path("tmp") / "structure_intent_fullscope" / "structure_intent_report_last.json"
LIVE_LATEST_FALLBACK_POLICY = "fullscope_live_latest_only_no_legacy_fallback"
LIVE_LATEST_CONSUMER_BOUNDARY = "readonly_live_latest_fullscope_only"


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _display_runtime_path(path: Path) -> str:
    for idx, part in enumerate(path.parts):
        if str(part) == "runtime_data":
            return Path(*path.parts[idx:]).as_posix()
    return path.as_posix()


def resolve_structure_intent_input_root_from_report_path(report_path: Path) -> Path:
    for idx, part in enumerate(report_path.parts):
        if str(part) == "runtime_data":
            return Path(*report_path.parts[: idx + 1])
    return report_path.parent.parent.parent


def load_structure_intent_live_latest(*, input_root: Path = DEFAULT_INPUT_ROOT) -> dict[str, Any]:
    report_path = input_root / FULLSCOPE_RELATIVE_PATH
    source_path = _display_runtime_path(report_path)
    payload = _try_read_json(report_path)
    if not isinstance(payload, dict):
        return {
            "status": "missing_fullscope_live_latest",
            "reason": "structure_intent_fullscope_missing",
            "source_mode": "structure_intent_fullscope",
            "source_path": source_path,
            "symbol_scope": "stock_daily_symbols",
            "research_only": True,
            "formal_use_allowed": False,
            "fallback_policy": LIVE_LATEST_FALLBACK_POLICY,
            "consumer_boundary": LIVE_LATEST_CONSUMER_BOUNDARY,
            "generated_at": "",
            "trade_date": "",
            "payload": {},
            "latest_window": {},
            "symbol_readout_map": {},
            "score_rows": {},
        }
    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    windows = results.get("windows") if isinstance(results.get("windows"), list) else []
    score_acceptance = (
        results.get("score_acceptance_read") if isinstance(results.get("score_acceptance_read"), dict) else {}
    )
    score_rows = (
        score_acceptance.get("score_rows") if isinstance(score_acceptance.get("score_rows"), dict) else {}
    )
    latest_window = windows[-1] if windows and isinstance(windows[-1], dict) else {}
    if not latest_window:
        return {
            "status": str(payload.get("status") or ("ready" if score_rows else "degraded")),
            "reason": "structure_intent_fullscope_windows_missing",
            "source_mode": "structure_intent_fullscope",
            "source_path": source_path,
            "symbol_scope": "stock_daily_symbols",
            "research_only": bool(payload.get("research_only", True)),
            "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
            "fallback_policy": LIVE_LATEST_FALLBACK_POLICY,
            "consumer_boundary": LIVE_LATEST_CONSUMER_BOUNDARY,
            "generated_at": str(payload.get("generated_at") or ""),
            "trade_date": "",
            "payload": payload,
            "latest_window": {},
            "symbol_readout_map": {},
            "score_rows": {str(key): dict(value) for key, value in score_rows.items() if isinstance(value, dict)},
        }
    symbol_map = (
        latest_window.get("symbol_readout_map")
        if isinstance(latest_window.get("symbol_readout_map"), dict)
        else {}
    )
    return {
        "status": str(latest_window.get("status") or payload.get("status") or ("ready" if symbol_map else "degraded")),
        "reason": "" if symbol_map else "structure_intent_fullscope_symbol_readout_map_missing",
        "source_mode": "structure_intent_fullscope",
        "source_path": source_path,
        "symbol_scope": str(
            latest_window.get("symbol_scope") or payload.get("symbol_scope") or "stock_daily_symbols"
        ),
        "research_only": bool(payload.get("research_only", True)),
        "formal_use_allowed": bool(payload.get("formal_use_allowed", False)),
        "fallback_policy": LIVE_LATEST_FALLBACK_POLICY,
        "consumer_boundary": LIVE_LATEST_CONSUMER_BOUNDARY,
        "generated_at": str(payload.get("generated_at") or ""),
        "trade_date": str(
            latest_window.get("trade_date")
            or latest_window.get("window_trade_date")
            or payload.get("trade_date")
            or ""
        ),
        "payload": payload,
        "latest_window": latest_window,
        "symbol_readout_map": {
            str(symbol): dict(row)
            for symbol, row in symbol_map.items()
            if str(symbol or "").strip() and isinstance(row, dict)
        },
        "score_rows": {str(key): dict(value) for key, value in score_rows.items() if isinstance(value, dict)},
    }


__all__ = [
    "DEFAULT_INPUT_ROOT",
    "FULLSCOPE_RELATIVE_PATH",
    "LIVE_LATEST_CONSUMER_BOUNDARY",
    "LIVE_LATEST_FALLBACK_POLICY",
    "load_structure_intent_live_latest",
    "resolve_structure_intent_input_root_from_report_path",
]
