"""
文件路径：zservices/sector/sector_resonance_daily_service.py
文件名：sector_resonance_daily_service.py
文件职责：生成板块共振日级 facts-only research 产物，供持仓续航 / 止盈节奏 shadow 与只读分析复用。
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from zinfra.persistence.unified_data_manager import get_local_unified_data_manager
from zservices.sector.sector_feature_provider import SectorFeatureProvider

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "sector_resonance_daily_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "sector_resonance_daily_history"
OUT_MANIFEST_LAST = RUNTIME_DIR / "sector_resonance_daily_manifest_last.json"
SCHEMA_VERSION = "sector_resonance_daily_v1"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_date(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    return None


def _safe_float(value: object) -> float | None:
    if not isinstance(value, (str, int, float)):
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out


def _path_text(path: Path) -> str:
    return str(path).replace("\\", "/")


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_trade_date(as_of_date: str | None) -> tuple[str | None, pd.DataFrame]:
    iso = _normalize_date(as_of_date)
    udm = get_local_unified_data_manager()
    provider = SectorFeatureProvider(udm)
    if iso:
        ymd = iso.replace("-", "")
        frame = provider.build_global_sector_summary_feature_frame(
            start_date=ymd,
            end_date=ymd,
            member_date=ymd,
        )
        if isinstance(frame, pd.DataFrame) and not frame.empty:
            return iso, frame

    daily_root = Path("trad_data") / "unified" / "raw" / "sector" / "ths_daily" / "daily"
    days = sorted(
        {
            p.name[:8]
            for p in daily_root.glob("*_ths_daily.csv")
            if len(p.name) >= 8 and p.name[:8].isdigit()
        }
    )
    if not days:
        return None, pd.DataFrame()
    ymd = days[-1]
    eff = f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:8]}"
    frame = provider.build_global_sector_summary_feature_frame(
        start_date=ymd,
        end_date=ymd,
        member_date=ymd,
    )
    return eff, frame if isinstance(frame, pd.DataFrame) else pd.DataFrame()


def generate_sector_resonance_daily_report(*, as_of_date: str | None = None, write: bool = False) -> dict[str, Any]:
    source_trade_date, frame = _resolve_trade_date(as_of_date)
    if not source_trade_date or not isinstance(frame, pd.DataFrame) or frame.empty:
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "no_data",
            "reason": "sector_summary_frame_missing",
            "as_of_date": _normalize_date(as_of_date),
            "source_trade_date": source_trade_date or "",
            "research_only": True,
            "facts_only": True,
            "no_behavior_change": True,
            "formal_use_allowed": False,
            "artifacts": {},
        }

    latest = frame.iloc[-1].to_dict()
    coverage = {
        "row_count": int(len(frame)),
        "start_date": str(frame.index.min().date()) if len(frame.index) else "",
        "end_date": str(frame.index.max().date()) if len(frame.index) else "",
    }
    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ready",
        "reason": "",
        "as_of_date": _normalize_date(as_of_date),
        "source_trade_date": str(source_trade_date),
        "research_only": True,
        "facts_only": True,
        "no_behavior_change": True,
        "formal_use_allowed": False,
        "usage_boundary": "sector_resonance_daily_research_only",
        "must_not_read_as": [
            "formal_trading_signal",
            "trading_policy_input",
            "position_sizing_input",
            "selector_registry_input",
            "rl_observation_reward_action_label_serving",
        ],
        "latest": {
            "sector_heat_resonance_score": _safe_float(latest.get("sector_heat_resonance_score")),
            "sector_breadth_ratio": _safe_float(latest.get("sector_breadth_ratio")),
            "sector_concentration_hhi": _safe_float(latest.get("sector_concentration_hhi")),
        },
        "freshness": {
            "source_trade_date": str(source_trade_date),
            "as_of_date": _normalize_date(as_of_date),
        },
        "coverage": coverage,
        "source_path": "zservices.sector.sector_feature_provider.SectorFeatureProvider.build_global_sector_summary_feature_frame",
        "artifacts": {},
    }
    if write:
        hist_path = OUT_HIST_DIR / f"{source_trade_date}_sector_resonance_daily.json"
        manifest = {
            "schema_version": "sector_resonance_daily_manifest_v1",
            "generated_at": payload["generated_at"],
            "research_only": True,
            "facts_only": True,
            "formal_use_allowed": False,
            "source_trade_date": str(source_trade_date),
            "artifacts": {
                "last_path": _path_text(OUT_LAST),
                "history_path": _path_text(hist_path),
                "manifest_last": _path_text(OUT_MANIFEST_LAST),
            },
        }
        _safe_write_json(OUT_LAST, payload)
        _safe_write_json(hist_path, payload)
        _safe_write_json(OUT_MANIFEST_LAST, manifest)
        artifacts = manifest.get("artifacts")
        payload["artifacts"] = artifacts if isinstance(artifacts, dict) else {}
    return payload


__all__ = ["generate_sector_resonance_daily_report"]
