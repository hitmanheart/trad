"""
文件路径：zservices/market_env/market_breadth_service.py
文件名：market_breadth_service.py
文件职责：
- 生成市场涨跌家数广度 facts-only 快照；
- 只读复用 stock_daily 日快照，不改变交易计划、选股、RL 或仓位行为。
"""

from __future__ import annotations

import json
import math
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import SupportsFloat, SupportsIndex

import pandas as pd

JsonDict = dict[str, object]
JsonRows = list[JsonDict]

MARKET_BREADTH_DAILY_SCHEMA_VERSION = "market_breadth_daily_v1"
DEFAULT_STOCK_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "stock" / "stock_daily" / "daily"
DEFAULT_SECTOR_DAILY_DIR = Path("trad_data") / "unified" / "raw" / "sector" / "ths_daily" / "daily"
DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER = Path("runtime_data") / "market_env_daily_facts_last.json"
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
MARKET_BREADTH_DAILY_LAST_NAME = "market_breadth_daily_last.json"
MARKET_BREADTH_DAILY_HISTORY_DIR_NAME = "market_breadth_daily_history"

CONSUMERS_ALLOWED_S1 = [
    "weekly_governance_review",
    "trading_plan_brief_readonly",
    "manual_review",
    "market_state_crosscheck_s1",
]
CONSUMERS_FORBIDDEN_S1 = [
    "trading_plan_generation.cap_factor",
    "trading_plan_generation.arbitration_weights",
    "stock_selector_registry",
    "lgbm_formal_training",
    "rl_reward",
    "rl_observation",
    "rl_action",
    "rl_label",
    "rl_serving",
    "orders",
    "positions",
    "team_gate_apply",
    "capital_behavior",
]


@dataclass(frozen=True)
class MarketBreadthConfig:
    min_valid_symbols: int = 100
    rolling_windows: tuple[int, ...] = (3, 5, 7)
    market_env_index_symbol: str = "000001.SH"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _normalize_trade_day(value: object) -> str:
    """将 payload 中的交易日统一为可比较的 YYYYMMDD；无效值返回空串。"""
    text = str(value or "").strip().replace("-", "")
    if len(text) != 8 or not text.isdigit():
        return ""
    try:
        return str(pd.Timestamp(text).date()).replace("-", "")
    except (TypeError, ValueError):
        return ""


def _published_last_day(path: Path) -> str:
    """读取当前 latest 指针日期；读取失败时按空值处理。"""
    if not path.exists():
        return ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return ""
    if not isinstance(raw, Mapping):
        return ""
    return _normalize_trade_day(raw.get("source_trade_date") or raw.get("as_of_date"))


def _safe_float(value: object) -> float | None:
    if value is None:
        return None
    if not isinstance(value, str | bytes | bytearray | SupportsFloat | SupportsIndex):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(parsed):
        return None
    return parsed


def _numeric_series(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(dtype="float64")
    return pd.to_numeric(frame[column], errors="coerce")


def _date_text(value: object) -> str:
    if value is None:
        return ""
    try:
        return str(pd.Timestamp(str(value)).date())
    except (TypeError, ValueError):
        return ""


def _parse_snapshot_date(path: Path) -> str | None:
    stem = path.stem
    raw = stem.split("_", 1)[0]
    if len(raw) != 8 or not raw.isdigit():
        return None
    try:
        return str(pd.Timestamp(raw).date())
    except (TypeError, ValueError):
        return None


def _discover_snapshot_paths(stock_daily_dir: Path, *, as_of_date: str | None) -> list[tuple[str, Path]]:
    if not stock_daily_dir.exists():
        return []
    as_of_ts = pd.Timestamp(str(as_of_date)).normalize() if as_of_date else None
    items: list[tuple[str, Path]] = []
    for path in sorted(stock_daily_dir.glob("*_stock_daily.csv")):
        parsed = _parse_snapshot_date(path)
        if not parsed:
            continue
        ts = pd.Timestamp(parsed).normalize()
        if as_of_ts is not None and ts > as_of_ts:
            continue
        items.append((str(ts.date()), path))
    return items


def _health_state(*, breadth: float | None, breadth_3d_trend: float | None) -> str:
    if breadth is None or not math.isfinite(float(breadth)):
        return "unknown"
    value = float(breadth)
    trend = float(breadth_3d_trend) if breadth_3d_trend is not None and math.isfinite(float(breadth_3d_trend)) else None
    if value < 0.40 and trend is not None and trend < -0.05:
        return "deteriorating"
    if value > 0.55:
        return "strong"
    if value >= 0.45:
        return "neutral"
    return "weak"


def _daily_counts(path: Path) -> JsonDict:
    frame = pd.read_csv(path)
    if "pct_chg" not in frame.columns:
        raise ValueError("pct_chg_column_missing")
    pct = pd.to_numeric(frame["pct_chg"], errors="coerce")
    valid = pct.dropna()
    up_count = int((valid > 0).sum())
    down_count = int((valid < 0).sum())
    flat_count = int((valid == 0).sum())
    valid_count = int(len(valid))
    breadth = float(up_count / valid_count) if valid_count > 0 else None
    down_breadth = float(down_count / valid_count) if valid_count > 0 else None
    net_breadth = float((up_count - down_count) / valid_count) if valid_count > 0 else None
    return {
        "source_row_count": int(len(frame)),
        "symbol_count": valid_count,
        "up_count": up_count,
        "down_count": down_count,
        "flat_count": flat_count,
        "invalid_pct_chg_count": int(pct.isna().sum()),
        "breadth": breadth,
        "down_breadth": down_breadth,
        "net_breadth": net_breadth,
    }


def _normalize_direction(value: object) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"up", "upward", "trend_up", "bull_market"}:
        return "up"
    if raw in {"down", "downward", "trend_down", "bear_market"}:
        return "down"
    return "flat"


def _direction_from_breadth(value: float | None) -> str:
    if value is None or not math.isfinite(float(value)):
        return "unknown"
    if float(value) > 0.55:
        return "up"
    if float(value) < 0.45:
        return "down"
    return "flat"


def _load_market_env_direction(
    *,
    pointer_path: Path,
    index_symbol: str,
    as_of_date: str,
) -> JsonDict:
    if not pointer_path.exists():
        return {"status": "missing_pointer", "direction": "unknown", "pointer_path": str(pointer_path).replace("\\", "/")}
    try:
        payload = json.loads(pointer_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError) as exc:
        return {"status": "invalid_pointer", "direction": "unknown", "reason": str(exc)}
    files = payload.get("files_by_index_symbol") if isinstance(payload.get("files_by_index_symbol"), dict) else {}
    symbol_payload = files.get(str(index_symbol)) if isinstance(files, dict) else None
    if not isinstance(symbol_payload, dict):
        return {"status": "index_symbol_missing", "direction": "unknown", "index_symbol": str(index_symbol)}
    path = Path(str(symbol_payload.get("path") or ""))
    if not path.exists():
        return {"status": "market_env_daily_facts_file_missing", "direction": "unknown", "path": str(path)}
    try:
        frame = pd.read_csv(path)
    except (OSError, ValueError, TypeError) as exc:
        return {"status": "market_env_daily_facts_read_error", "direction": "unknown", "reason": str(exc), "path": str(path)}
    required = {"trade_date", "market_trend_direction"}
    if not required.issubset(set(frame.columns)):
        return {
            "status": "market_env_daily_facts_columns_missing",
            "direction": "unknown",
            "missing_columns": sorted(required - set(frame.columns)),
        }
    frame["trade_date"] = pd.to_datetime(frame["trade_date"], errors="coerce").dt.normalize()
    frame = frame.dropna(subset=["trade_date"]).sort_values("trade_date")
    if frame.empty:
        return {"status": "market_env_daily_facts_empty", "direction": "unknown", "path": str(path)}
    as_of_ts = pd.Timestamp(str(as_of_date)).normalize()
    subset = frame.loc[frame["trade_date"] <= as_of_ts]
    if subset.empty:
        return {"status": "market_env_daily_facts_no_prior_row", "direction": "unknown", "required_as_of_date": str(as_of_ts.date())}
    row = subset.iloc[-1]
    return {
        "status": "ready",
        "direction": _normalize_direction(row.get("market_trend_direction")),
        "raw_direction": str(row.get("market_trend_direction") or ""),
        "resolved_trade_date": _date_text(row.get("trade_date")),
        "index_symbol": str(index_symbol),
        "path": str(path).replace("\\", "/"),
    }


def _load_sector_breadth(
    *,
    sector_daily_dir: Path,
    as_of_date: str,
) -> JsonDict:
    ymd = pd.Timestamp(str(as_of_date)).strftime("%Y%m%d")
    path = sector_daily_dir / f"{ymd}_ths_daily.csv"
    if not path.exists():
        return {"status": "sector_daily_snapshot_missing", "direction": "unknown", "path": str(path).replace("\\", "/")}
    try:
        frame = pd.read_csv(path)
    except (OSError, ValueError, TypeError) as exc:
        return {"status": "sector_daily_read_error", "direction": "unknown", "reason": str(exc), "path": str(path).replace("\\", "/")}
    pct_col = "pct_change" if "pct_change" in frame.columns else ("pct_chg" if "pct_chg" in frame.columns else None)
    if pct_col is None:
        return {"status": "sector_pct_change_column_missing", "direction": "unknown", "path": str(path).replace("\\", "/")}
    pct = pd.to_numeric(frame[pct_col], errors="coerce").dropna()
    if pct.empty:
        return {"status": "sector_pct_change_empty", "direction": "unknown", "path": str(path).replace("\\", "/")}
    breadth = float((pct > 0).mean())
    return {
        "status": "ready",
        "direction": _direction_from_breadth(breadth),
        "sector_breadth_ratio": breadth,
        "sector_count": int(len(pct)),
        "up_count": int((pct > 0).sum()),
        "down_count": int((pct < 0).sum()),
        "flat_count": int((pct == 0).sum()),
        "path": str(path).replace("\\", "/"),
    }


def _build_market_state_crosscheck(
    *,
    market_env_direction: Mapping[str, object],
    sector_breadth: Mapping[str, object],
    stock_direction: str,
    stock_breadth: float | None,
) -> JsonDict:
    index_dir = str(market_env_direction.get("direction") or "unknown")
    sector_dir = str(sector_breadth.get("direction") or "unknown")
    stock_dir = str(stock_direction or "unknown")
    dirs = [index_dir, sector_dir, stock_dir]
    ready = str(market_env_direction.get("status")) == "ready" and str(sector_breadth.get("status")) == "ready" and stock_dir != "unknown"
    signal = "UNKNOWN"
    risk_note = "inputs_not_ready"
    if ready:
        up_count = sum(1 for x in dirs if x == "up")
        down_count = sum(1 for x in dirs if x == "down")
        flat_count = sum(1 for x in dirs if x == "flat")
        if up_count == 3:
            signal = "GREEN"
            risk_note = "index_sector_stock_breadth_all_up"
        elif down_count == 3:
            signal = "DOWN"
            risk_note = "index_sector_stock_breadth_all_down"
        elif index_dir == "up" and sector_dir == "down" and stock_dir == "down":
            signal = "RED"
            risk_note = "index_up_but_sector_and_stock_breadth_down"
        elif max(up_count, down_count, flat_count) >= 2:
            signal = "YELLOW"
            risk_note = "two_sources_agree_one_source_diverges"
        else:
            signal = "DIVERGENT"
            risk_note = "three_sources_diverge"
    return {
        "status": "ready" if ready else "partial",
        "signal": signal,
        "risk_note": risk_note,
        "index_direction": index_dir,
        "sector_direction": sector_dir,
        "stock_direction": stock_dir,
        "stock_breadth": stock_breadth,
        "sector_breadth_ratio": sector_breadth.get("sector_breadth_ratio"),
        "market_env_source": market_env_direction,
        "sector_breadth_source": sector_breadth,
        "claim_boundary": "facts_only_no_trading_behavior_change",
        "no_behavior_change": True,
    }


def _error_payload(*, reason: str, as_of_date: str | None, source_snapshot_path: str = "") -> JsonDict:
    return {
        "schema_version": MARKET_BREADTH_DAILY_SCHEMA_VERSION,
        "status": "error",
        "reason": str(reason),
        "generated_at_utc": _utc_now_iso(),
        "run_id": uuid.uuid4().hex[:12],
        "as_of_date": str(as_of_date or ""),
        "source_snapshot_path": str(source_snapshot_path),
        "claim_boundary": "facts_only_no_trading_behavior_change",
        "consumers_allowed": list(CONSUMERS_ALLOWED_S1),
        "consumers_forbidden": list(CONSUMERS_FORBIDDEN_S1),
        "no_behavior_change": True,
        "artifacts": {},
    }


def generate_market_breadth_daily_report(
    *,
    as_of_date: str | None = None,
    stock_daily_dir: str | Path = DEFAULT_STOCK_DAILY_DIR,
    sector_daily_dir: str | Path = DEFAULT_SECTOR_DAILY_DIR,
    market_env_daily_facts_pointer: str | Path = DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER,
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    write: bool = True,
    publish_last: bool = True,
    config: MarketBreadthConfig | None = None,
) -> JsonDict:
    cfg = config or MarketBreadthConfig()
    stock_dir = Path(stock_daily_dir)
    snapshots = _discover_snapshot_paths(stock_dir, as_of_date=as_of_date)
    if not snapshots:
        return _error_payload(reason="stock_daily_snapshot_missing", as_of_date=as_of_date)

    rows: JsonRows = []
    for date_str, path in snapshots:
        try:
            counts = _daily_counts(path)
        except ValueError as exc:
            if path == snapshots[-1][1]:
                return _error_payload(
                    reason=str(exc),
                    as_of_date=as_of_date or date_str,
                    source_snapshot_path=str(path).replace("\\", "/"),
                )
            continue
        rows.append({"source_trade_date": date_str, "source_snapshot_path": path, **counts})
    if not rows:
        return _error_payload(reason="pct_chg_column_missing", as_of_date=as_of_date)

    frame = pd.DataFrame(rows).sort_values("source_trade_date").reset_index(drop=True)
    for window in cfg.rolling_windows:
        frame[f"breadth_{window}d_avg"] = pd.to_numeric(frame["breadth"], errors="coerce").rolling(window, min_periods=1).mean()
    breadth_series = _numeric_series(frame, "breadth")
    frame["breadth_3d_trend"] = breadth_series - _numeric_series(frame, "breadth_3d_avg")
    frame["breadth_5d_trend"] = breadth_series - _numeric_series(frame, "breadth_5d_avg")

    latest = frame.iloc[-1].to_dict()
    source_path = Path(str(latest.get("source_snapshot_path")))
    source_trade_date = str(latest.get("source_trade_date") or "")
    valid_count = int(_safe_float(latest.get("symbol_count")) or 0)
    status = "ready" if valid_count >= int(cfg.min_valid_symbols) else "partial"
    reason = "" if status == "ready" else "valid_symbol_count_below_minimum"

    breadth_value = _safe_float(latest.get("breadth"))
    down_breadth_value = _safe_float(latest.get("down_breadth"))
    net_breadth_value = _safe_float(latest.get("net_breadth"))
    breadth_3d_avg_value = _safe_float(latest.get("breadth_3d_avg"))
    breadth_5d_avg_value = _safe_float(latest.get("breadth_5d_avg"))
    breadth_7d_avg_value = _safe_float(latest.get("breadth_7d_avg"))
    trend_value = _safe_float(latest.get("breadth_3d_trend"))
    breadth_5d_trend_value = _safe_float(latest.get("breadth_5d_trend"))
    stock_direction = _direction_from_breadth(breadth_value)
    market_env_direction = _load_market_env_direction(
        pointer_path=Path(market_env_daily_facts_pointer),
        index_symbol=str(cfg.market_env_index_symbol),
        as_of_date=source_trade_date,
    )
    sector_breadth = _load_sector_breadth(
        sector_daily_dir=Path(sector_daily_dir),
        as_of_date=source_trade_date,
    )
    crosscheck = _build_market_state_crosscheck(
        market_env_direction=market_env_direction,
        sector_breadth=sector_breadth,
        stock_direction=stock_direction,
        stock_breadth=breadth_value,
    )
    payload: JsonDict = {
        "schema_version": MARKET_BREADTH_DAILY_SCHEMA_VERSION,
        "status": status,
        "reason": reason,
        "generated_at_utc": _utc_now_iso(),
        "run_id": uuid.uuid4().hex[:12],
        "as_of_date": str(as_of_date or source_trade_date),
        "source_snapshot_path": str(source_path).replace("\\", "/"),
        "source_trade_date": source_trade_date,
        "source_row_count": int(_safe_float(latest.get("source_row_count")) or 0),
        "symbol_count": valid_count,
        "up_count": int(_safe_float(latest.get("up_count")) or 0),
        "down_count": int(_safe_float(latest.get("down_count")) or 0),
        "flat_count": int(_safe_float(latest.get("flat_count")) or 0),
        "invalid_pct_chg_count": int(_safe_float(latest.get("invalid_pct_chg_count")) or 0),
        "breadth": breadth_value,
        "down_breadth": down_breadth_value,
        "net_breadth": net_breadth_value,
        "breadth_3d_avg": breadth_3d_avg_value,
        "breadth_5d_avg": breadth_5d_avg_value,
        "breadth_7d_avg": breadth_7d_avg_value,
        "breadth_3d_trend": trend_value,
        "breadth_5d_trend": breadth_5d_trend_value,
        "health_state": _health_state(
            breadth=breadth_value,
            breadth_3d_trend=trend_value,
        ),
        "market_state_crosscheck": crosscheck,
        "claim_boundary": "facts_only_no_trading_behavior_change",
        "consumers_allowed": list(CONSUMERS_ALLOWED_S1),
        "consumers_forbidden": list(CONSUMERS_FORBIDDEN_S1),
        "no_behavior_change": True,
        "artifacts": {},
    }

    if write:
        root = Path(output_root)
        last_path = root / MARKET_BREADTH_DAILY_LAST_NAME
        history_path = (
            root
            / MARKET_BREADTH_DAILY_HISTORY_DIR_NAME
            / f"{source_trade_date}_{payload['run_id']}_market_breadth_daily.json"
        )
        last_published = False
        last_publish_skip_reason = ""
        if publish_last:
            existing_last_day = _published_last_day(last_path)
            source_day = _normalize_trade_day(source_trade_date)
            if existing_last_day and (not source_day or source_day < existing_last_day):
                last_publish_skip_reason = "latest_pointer_regression"
            else:
                last_published = True
        payload["artifacts"] = {
            "last_path": str(last_path).replace("\\", "/") if last_published else None,
            "history_path": str(history_path).replace("\\", "/"),
            "last_published": last_published,
            "last_publish_skip_reason": last_publish_skip_reason or None,
        }
        if last_published:
            _safe_write_json(last_path, payload)
        _safe_write_json(history_path, payload)

    return payload


__all__ = [
    "CONSUMERS_ALLOWED_S1",
    "CONSUMERS_FORBIDDEN_S1",
    "DEFAULT_OUTPUT_ROOT",
    "DEFAULT_SECTOR_DAILY_DIR",
    "DEFAULT_MARKET_ENV_DAILY_FACTS_POINTER",
    "DEFAULT_STOCK_DAILY_DIR",
    "MARKET_BREADTH_DAILY_SCHEMA_VERSION",
    "MarketBreadthConfig",
    "generate_market_breadth_daily_report",
]
