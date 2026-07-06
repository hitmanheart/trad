"""
文件路径：zservices/preflight/theme_structure_research_readout_service.py
文件名：theme_structure_research_readout_service.py
文件职责：生成主线结构 research-only 当前读板，供后续 default briefing 原型和人工复盘只读参考。
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypedDict

import pandas as pd

DEFAULT_INPUT_ROOT = Path("runtime_data")
DEFAULT_RAW_ROOT = Path("trad_data") / "unified" / "raw" / "sector"
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
DEFAULT_HISTORY_KEEP = 10
SCHEMA_VERSION = "theme_structure_research_readout_v1"
BRIEF_PREVIEW_SCHEMA_VERSION = "theme_structure_brief_preview_v1"
USAGE_BOUNDARY = "theme_structure_research_readonly"
OUT_LAST_RELATIVE_PATH = Path("tmp") / "theme_structure_research_readout_last.json"
OUT_HISTORY_DIR_RELATIVE_PATH = Path("tmp") / "theme_structure_research_readout_history"
MUST_NOT_READ_AS = [
    "formal_trading_signal",
    "trading_plan_generation",
    "orders",
    "positions",
    "team_gate_apply",
    "position_sizing_input",
    "trading_policy_input",
    "selector_registry_input",
    "rl_observation_reward_action_label_serving",
]
STATUS_RULES = {
    "risk_off_broad_decline": {
        "headline": "广泛退潮",
        "reason": "全市场广度和板块共振同时偏弱，当前更像普跌或退潮。",
        "confidence": "medium",
    },
    "localized_resilience": {
        "headline": "局部活口",
        "reason": "全市场偏弱，但少数主题仍有价格和资金承接，更像局部活口而非主线扩散。",
        "confidence": "medium",
    },
    "emotional_repair": {
        "headline": "情绪修复",
        "reason": "市场广度正在修复，板块共振未明显转强，仍属修复早段观察。",
        "confidence": "low",
    },
    "diffusion_attempt": {
        "headline": "扩散尝试",
        "reason": "市场广度、板块广度与板块共振同步走强，出现扩散尝试迹象。",
        "confidence": "medium",
    },
    "mixed_rotation": {
        "headline": "轮动混合",
        "reason": "市场与板块信号分化，当前更像轮动而非单一高置信主线。",
        "confidence": "low",
    },
}


class ThemeStructureThemeRow(TypedDict):
    theme_type: str
    ts_code: str
    theme_name: str
    daily_pct_change: float | None
    moneyflow_pct_change: float | None
    net_amount: float
    company_num: int
    lead_stock: str
    net_buy_amount: float | None
    net_sell_amount: float | None
    theme_read: str
    confidence: str


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _prune_history(history_dir: Path, keep: int) -> None:
    rows = sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for path in rows[int(max(0, keep)) :]:
        try:
            path.unlink()
        except OSError:
            continue


def _normalize_iso(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 8 and s.isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        return s
    return None


def _to_ymd(value: str | None) -> str | None:
    iso = _normalize_iso(value)
    return iso.replace("-", "") if iso else None


def _safe_float(value: object) -> float | None:
    try:
        if value is None:
            return None
        if isinstance(value, str) and value == "":
            return None
        if not isinstance(value, (str, bytes, int, float)):
            return None
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _safe_dict(value: object) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    return {}


def _numeric_series(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series([None] * len(frame), index=frame.index)
    return pd.to_numeric(frame[column], errors="coerce")


def _load_json_for_as_of(
    *,
    input_root: Path,
    last_relative_path: Path,
    history_dir_name: str,
    as_of_date: str | None,
) -> tuple[dict[str, Any] | None, str | None]:
    if as_of_date:
        history_dir = input_root / history_dir_name
        history_rows: list[Path] = []
        if history_dir.exists():
            for pattern in (f"{str(as_of_date)}__*.json", f"{str(as_of_date)}_*.json"):
                history_rows.extend(sorted(history_dir.glob(pattern)))
        if history_rows:
            chosen = history_rows[-1]
            payload = _try_read_json(chosen)
            if isinstance(payload, dict):
                return payload, chosen.as_posix()
    last_path = input_root / last_relative_path
    payload = _try_read_json(last_path)
    if isinstance(payload, dict):
        return payload, last_path.as_posix()
    return None, None


def _resolve_snapshot_path(snapshot_dir: Path, suffix: str, as_of_date: str | None) -> Path | None:
    if not snapshot_dir.exists():
        return None
    as_of_ymd = _to_ymd(as_of_date)
    chosen: Path | None = None
    chosen_key = ""
    for path in sorted(snapshot_dir.glob(f"*{suffix}")):
        raw = path.name[:8]
        if len(raw) != 8 or not raw.isdigit():
            continue
        if as_of_ymd and raw > as_of_ymd:
            continue
        if raw >= chosen_key:
            chosen = path
            chosen_key = raw
    return chosen


def _resolve_member_snapshot_path(snapshot_dir: Path, as_of_date: str | None) -> Path | None:
    if not snapshot_dir.exists():
        return None
    as_of_ymd = _to_ymd(as_of_date)
    chosen: Path | None = None
    chosen_key = ""
    for path in sorted(snapshot_dir.glob("ths_member_*.csv")):
        name = path.name
        raw = name[len("ths_member_") : len("ths_member_") + 8]
        if len(raw) != 8 or not raw.isdigit():
            continue
        if as_of_ymd and raw > as_of_ymd:
            continue
        if raw >= chosen_key:
            chosen = path
            chosen_key = raw
    return chosen


def _member_snapshot_date(path: Path | None) -> str | None:
    if path is None:
        return None
    name = path.name
    prefix = "ths_member_"
    if not name.startswith(prefix):
        return None
    raw = name[len(prefix) : len(prefix) + 8]
    return _normalize_iso(raw)


def _read_csv(path: Path | None) -> pd.DataFrame:
    if path is None or not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except (
        OSError,
        UnicodeDecodeError,
        ValueError,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
    ):
        return pd.DataFrame()


def _resolve_member_window_segment(member_snapshot_date: str | None) -> str:
    ymd = _to_ymd(member_snapshot_date)
    if not ymd:
        return "unknown"
    if ymd >= "20260301":
        return "safe"
    if ymd >= "20240507":
        return "anchored"
    return "anchored_extended"


def _prepare_theme_rows(
    *,
    moneyflow_df: pd.DataFrame,
    daily_df: pd.DataFrame,
    theme_type: str,
    top_n: int = 3,
) -> list[ThemeStructureThemeRow]:
    if moneyflow_df.empty:
        return []
    frame = moneyflow_df.copy()
    theme_name_col = "industry" if theme_type == "industry" else "name"
    if theme_name_col not in frame.columns or "ts_code" not in frame.columns:
        return []

    daily_pct_col = "pct_change" if "pct_change" in daily_df.columns else ("pct_chg" if "pct_chg" in daily_df.columns else None)
    daily_part = pd.DataFrame()
    if daily_pct_col and "ts_code" in daily_df.columns:
        daily_part = daily_df[["ts_code", daily_pct_col]].copy()
        daily_part = daily_part.rename(columns={daily_pct_col: "daily_pct_change"})

    frame["net_amount"] = _numeric_series(frame, "net_amount")
    frame["pct_change"] = _numeric_series(frame, "pct_change")
    frame["company_num"] = _numeric_series(frame, "company_num")
    frame["net_buy_amount"] = _numeric_series(frame, "net_buy_amount")
    frame["net_sell_amount"] = _numeric_series(frame, "net_sell_amount")
    frame["theme_name"] = frame[theme_name_col].astype(str)
    if not daily_part.empty:
        frame = frame.merge(daily_part, on="ts_code", how="left")
    else:
        frame["daily_pct_change"] = _numeric_series(frame, "pct_change")
    frame = frame.dropna(subset=["ts_code", "theme_name", "net_amount"])
    if frame.empty:
        return []
    frame = frame.sort_values(
        by=["net_amount", "daily_pct_change", "company_num"],
        ascending=[False, False, False],
    ).head(int(max(1, top_n)))

    rows: list[ThemeStructureThemeRow] = []
    for _, row in frame.iterrows():
        daily_pct = _safe_float(row.get("daily_pct_change"))
        net_amount = _safe_float(row.get("net_amount")) or 0.0
        company_num = int(row.get("company_num") or 0)
        if daily_pct is not None and daily_pct >= 2.0 and net_amount > 0:
            read = "price_and_flow_confirmed"
            confidence = "medium"
        elif daily_pct is not None and daily_pct > 0 and net_amount > 0:
            read = "flow_supported_rebound"
            confidence = "medium"
        elif daily_pct is not None and daily_pct > 0:
            read = "price_only_rebound"
            confidence = "low"
        elif net_amount > 0:
            read = "flow_probe_without_price"
            confidence = "low"
        else:
            read = "weak"
            confidence = "low"
        rows.append(
            {
                "theme_type": theme_type,
                "ts_code": str(row.get("ts_code") or ""),
                "theme_name": str(row.get("theme_name") or ""),
                "daily_pct_change": daily_pct,
                "moneyflow_pct_change": _safe_float(row.get("pct_change")),
                "net_amount": net_amount,
                "company_num": company_num,
                "lead_stock": str(row.get("lead_stock") or ""),
                "net_buy_amount": _safe_float(row.get("net_buy_amount")),
                "net_sell_amount": _safe_float(row.get("net_sell_amount")),
                "theme_read": read,
                "confidence": confidence,
            }
        )
    return rows


def _build_theme_structure_status(
    *,
    market_breadth: Mapping[str, object] | None,
    sector_resonance: Mapping[str, object] | None,
    selected_themes: list[ThemeStructureThemeRow],
) -> tuple[str, list[str]]:
    market_breadth_dict = _safe_dict(market_breadth)
    sector_resonance_dict = _safe_dict(sector_resonance)
    breadth = _safe_float(market_breadth_dict.get("breadth"))
    breadth_trend = _safe_float(market_breadth_dict.get("breadth_3d_trend"))
    latest = _safe_dict(sector_resonance_dict.get("latest"))
    resonance = _safe_float(latest.get("sector_heat_resonance_score"))
    sector_breadth = _safe_float(latest.get("sector_breadth_ratio"))
    positive_theme_count = sum(
        1
        for row in selected_themes
        if (_safe_float(row.get("daily_pct_change")) or 0.0) > 0 and (_safe_float(row.get("net_amount")) or 0.0) > 0
    )
    risk_flags: list[str] = []
    if breadth is not None and breadth < 0.35:
        risk_flags.append("market_breadth_weak")
    if resonance is not None and resonance <= -0.2:
        risk_flags.append("sector_resonance_weak")
    if any(int(row.get("company_num") or 0) < 10 for row in selected_themes):
        risk_flags.append("narrow_theme_sample")

    if breadth is None or resonance is None:
        return "mixed_rotation", risk_flags + ["insufficient_market_or_sector_facts"]
    if breadth <= 0.35 and resonance <= -0.2:
        if positive_theme_count >= 2:
            return "localized_resilience", risk_flags + ["not_diffusion_confirmed"]
        return "risk_off_broad_decline", risk_flags
    if breadth_trend is not None and breadth_trend >= 0.08 and breadth >= 0.45 and resonance >= -0.05:
        return "emotional_repair", risk_flags
    if breadth >= 0.55 and (sector_breadth or 0.0) >= 0.50 and resonance >= 0.25:
        return "diffusion_attempt", risk_flags
    return "mixed_rotation", risk_flags + ["not_diffusion_confirmed"]


def generate_theme_structure_research_readout(
    *,
    as_of_date: str | None = None,
    input_root: Path = DEFAULT_INPUT_ROOT,
    raw_root: Path = DEFAULT_RAW_ROOT,
    output_root: Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    history_keep: int = DEFAULT_HISTORY_KEEP,
) -> dict[str, Any]:
    resolved_as_of = _normalize_iso(as_of_date)
    market_breadth, market_breadth_path = _load_json_for_as_of(
        input_root=input_root,
        last_relative_path=Path("market_breadth_daily_last.json"),
        history_dir_name="market_breadth_daily_history",
        as_of_date=resolved_as_of,
    )
    sector_resonance, sector_resonance_path = _load_json_for_as_of(
        input_root=input_root,
        last_relative_path=Path("sector_resonance_daily_last.json"),
        history_dir_name="sector_resonance_daily_history",
        as_of_date=resolved_as_of,
    )

    ths_daily_path = _resolve_snapshot_path(raw_root / "ths_daily" / "daily", "_ths_daily.csv", resolved_as_of)
    industry_path = _resolve_snapshot_path(raw_root / "moneyflow_ind_ths" / "daily", "_moneyflow_ind_ths.csv", resolved_as_of)
    concept_path = _resolve_snapshot_path(raw_root / "moneyflow_cnt_ths" / "daily", "_moneyflow_cnt_ths.csv", resolved_as_of)
    member_path = _resolve_member_snapshot_path(raw_root / "ths_member", resolved_as_of)

    daily_df = _read_csv(ths_daily_path)
    industry_df = _read_csv(industry_path)
    concept_df = _read_csv(concept_path)

    selected_themes = [
        *_prepare_theme_rows(moneyflow_df=industry_df, daily_df=daily_df, theme_type="industry"),
        *_prepare_theme_rows(moneyflow_df=concept_df, daily_df=daily_df, theme_type="concept"),
    ]
    selected_themes = sorted(
        selected_themes,
        key=lambda row: (
            _safe_float(row.get("net_amount")) or 0.0,
            _safe_float(row.get("daily_pct_change")) or 0.0,
            int(row.get("company_num") or 0),
        ),
        reverse=True,
    )[:6]

    member_snapshot_anchor_date = _member_snapshot_date(member_path)
    member_window_segment = _resolve_member_window_segment(member_snapshot_anchor_date)
    theme_status, risk_flags = _build_theme_structure_status(
        market_breadth=market_breadth,
        sector_resonance=sector_resonance,
        selected_themes=selected_themes,
    )
    status_meta = STATUS_RULES.get(theme_status, STATUS_RULES["mixed_rotation"])
    freshness = {
        "market_breadth_as_of_date": str((market_breadth or {}).get("as_of_date") or ""),
        "sector_resonance_as_of_date": str((sector_resonance or {}).get("as_of_date") or ""),
        "ths_daily_trade_date": _normalize_iso(ths_daily_path.name[:8]) if ths_daily_path else None,
        "industry_moneyflow_trade_date": _normalize_iso(industry_path.name[:8]) if industry_path else None,
        "concept_moneyflow_trade_date": _normalize_iso(concept_path.name[:8]) if concept_path else None,
        "member_snapshot_anchor_date": member_snapshot_anchor_date,
    }
    evidence = {
        "market_breadth_crosscheck_signal": (
            ((market_breadth or {}).get("market_state_crosscheck") or {}).get("signal")
            if isinstance((market_breadth or {}).get("market_state_crosscheck"), dict)
            else ""
        ),
        "market_breadth": _safe_float((market_breadth or {}).get("breadth")),
        "market_breadth_3d_trend": _safe_float((market_breadth or {}).get("breadth_3d_trend")),
        "market_health_state": str((market_breadth or {}).get("health_state") or ""),
        "sector_heat_resonance_score": _safe_float(((sector_resonance or {}).get("latest") or {}).get("sector_heat_resonance_score")),
        "sector_breadth_ratio": _safe_float(((sector_resonance or {}).get("latest") or {}).get("sector_breadth_ratio")),
        "sector_concentration_hhi": _safe_float(((sector_resonance or {}).get("latest") or {}).get("sector_concentration_hhi")),
    }
    input_sources = {
        "market_breadth": market_breadth_path,
        "sector_resonance": sector_resonance_path,
        "ths_daily": ths_daily_path.as_posix() if ths_daily_path else None,
        "industry_moneyflow": industry_path.as_posix() if industry_path else None,
        "concept_moneyflow": concept_path.as_posix() if concept_path else None,
        "ths_member": member_path.as_posix() if member_path else None,
    }

    if not isinstance(market_breadth, dict) or not isinstance(sector_resonance, dict):
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "missing_inputs",
            "reason": "market_breadth_or_sector_resonance_missing",
            "research_only": True,
            "formal_use_allowed": False,
            "usage_boundary": USAGE_BOUNDARY,
            "must_not_read_as": list(MUST_NOT_READ_AS),
            "theme_structure_brief_preview": {
                "schema_version": BRIEF_PREVIEW_SCHEMA_VERSION,
                "status": "missing",
                "as_of_date": resolved_as_of,
                "themes": [],
                "confidence": "low",
                "evidence": evidence,
                "risk_flags": ["missing_required_facts"],
                "input_data_freshness": freshness,
            },
            "input_sources": input_sources,
        }

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "ready" if selected_themes else "degraded",
        "reason": "" if selected_themes else "theme_rows_missing",
        "research_only": True,
        "formal_use_allowed": False,
        "usage_boundary": USAGE_BOUNDARY,
        "must_not_read_as": list(MUST_NOT_READ_AS),
        "as_of_date": resolved_as_of or str((market_breadth or {}).get("as_of_date") or ""),
        "member_window_segment": member_window_segment,
        "member_lookahead_risk": "low" if member_window_segment == "safe" else "acknowledged",
        "member_snapshot_anchor_date": member_snapshot_anchor_date,
        "theme_structure_status": theme_status,
        "theme_structure_headline": str(status_meta.get("headline") or ""),
        "theme_structure_reason": str(status_meta.get("reason") or ""),
        "theme_structure_confidence": str(status_meta.get("confidence") or "low"),
        "selected_themes": selected_themes,
        "evidence": evidence,
        "risk_flags": risk_flags,
        "input_data_freshness": freshness,
        "input_sources": input_sources,
        "theme_structure_brief_preview": {
            "schema_version": BRIEF_PREVIEW_SCHEMA_VERSION,
            "status": "ready" if selected_themes else "degraded",
            "as_of_date": resolved_as_of or str((market_breadth or {}).get("as_of_date") or ""),
            "theme_structure_status": theme_status,
            "theme_structure_reason": str(status_meta.get("reason") or ""),
            "theme_structure_confidence": str(status_meta.get("confidence") or "low"),
            "themes": selected_themes[:4],
            "confidence": str(status_meta.get("confidence") or "low"),
            "evidence": evidence,
            "risk_flags": risk_flags,
            "input_data_freshness": freshness,
        },
    }
    if write:
        out_last = output_root / OUT_LAST_RELATIVE_PATH
        history_dir = output_root / OUT_HISTORY_DIR_RELATIVE_PATH
        history_name = f"{payload['as_of_date'] or datetime.now(timezone.utc).strftime('%Y-%m-%d')}_theme_structure_research_readout.json"
        _safe_write_json(out_last, payload)
        _safe_write_json(history_dir / history_name, payload)
        _prune_history(history_dir, history_keep)
        payload["artifacts"] = {
            "last_path": out_last.as_posix(),
            "history_dir": history_dir.as_posix(),
        }
    return payload


__all__ = [
    "DEFAULT_HISTORY_KEEP",
    "DEFAULT_INPUT_ROOT",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_RAW_ROOT",
    "OUT_HISTORY_DIR_RELATIVE_PATH",
    "OUT_LAST_RELATIVE_PATH",
    "generate_theme_structure_research_readout",
]
