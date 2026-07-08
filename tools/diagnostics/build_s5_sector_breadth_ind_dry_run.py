"""
文件路径：tools/diagnostics/build_s5_sector_breadth_ind_dry_run.py
文件名：build_s5_sector_breadth_ind_dry_run.py
文件职责：
- 只读计算 S5 板块内部成分股涨跌家数 research-only 样例；
- 默认只打印 JSON，不写正式 latest/history，不接 brief/weekly/UI/selector/RL；
- 用于验证 breadth_ind 是否具备继续做板块生命周期诊断的价值。
"""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

SCHEMA_VERSION = "s5_sector_breadth_ind_dry_run_v1"
DEFAULT_RAW_ROOT = Path("trad_data") / "unified" / "raw"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _normalize_yyyymmdd(value: str | None) -> str:
    text = str(value or "").strip()
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        text = text.replace("-", "")
    return text if len(text) == 8 and text.isdigit() else ""


def _safe_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return out if np.isfinite(out) else None


def _rolling_mean(series: pd.Series[Any], *, window: int) -> pd.Series[Any]:
    numeric = pd.to_numeric(series, errors="coerce")
    if isinstance(numeric, pd.Series):
        return numeric.rolling(window=int(window), min_periods=1).mean()
    return pd.Series([np.nan] * len(series), index=series.index)


def _date_from_name(path: Path, prefix: str) -> str:
    name = path.name
    if prefix and name.startswith(prefix):
        tail = name[len(prefix) :]
        return tail[:8] if len(tail) >= 8 and tail[:8].isdigit() else ""
    return name[:8] if len(name) >= 8 and name[:8].isdigit() else ""


def _dated_files(root: Path, prefix: str = "") -> list[tuple[str, Path]]:
    if not root.exists():
        return []
    out: list[tuple[str, Path]] = []
    for path in root.glob("*.csv"):
        day = _date_from_name(path, prefix)
        if day:
            out.append((day, path))
    return sorted(out, key=lambda item: item[0])


def _resolve_effective_snapshot(root: Path, prefix: str, requested_date: str) -> tuple[str, Path | None, str]:
    files = _dated_files(root, prefix=prefix)
    if not files:
        return "", None, "missing_snapshot"
    eligible = [(day, path) for day, path in files if day <= requested_date]
    if eligible:
        day, path = eligible[-1]
        return day, path, "eligible_snapshot"
    day, path = files[0]
    return day, path, "earliest_anchor_proxy"


def _latest_stock_daily_dates(raw_root: Path, limit: int) -> list[str]:
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    files = _dated_files(daily_dir)
    return [day for day, _ in files[-int(limit) :]]


def _window_dates(raw_root: Path, requested_dates: list[str], lookback: int) -> list[str]:
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    all_days = [day for day, _ in _dated_files(daily_dir)]
    wanted: set[str] = set()
    for day in requested_dates:
        if day not in all_days:
            wanted.add(day)
            continue
        idx = all_days.index(day)
        start = max(0, idx - max(0, int(lookback) - 1))
        wanted.update(all_days[start : idx + 1])
    return sorted(wanted)


def _read_csv(path: Path | None) -> pd.DataFrame:
    if path is None or not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except (OSError, UnicodeDecodeError, pd.errors.ParserError, ValueError):
        return pd.DataFrame()


def _load_sector_type_map(raw_root: Path, requested_date: str) -> tuple[dict[str, dict[str, str]], dict[str, Any]]:
    index_day, index_path, status = _resolve_effective_snapshot(
        raw_root / "sector" / "ths_index",
        "ths_index_",
        requested_date,
    )
    frame = _read_csv(index_path)
    out: dict[str, dict[str, str]] = {}
    if {"ts_code", "name", "type"}.issubset(set(frame.columns)):
        for _, row in frame.iterrows():
            ts_code = str(row.get("ts_code") or "").strip()
            if not ts_code:
                continue
            out[ts_code] = {
                "sector_name": str(row.get("name") or "").strip(),
                "sector_type": str(row.get("type") or "").strip().upper(),
            }
    return out, {
        "status": status,
        "effective_date": index_day,
        "path": str(index_path or "").replace("\\", "/"),
        "row_count": int(len(frame)) if isinstance(frame, pd.DataFrame) else 0,
    }


def _member_claim_boundary(*, requested_date: str, effective_date: str, status: str) -> tuple[str, bool, int | None]:
    if not effective_date:
        return "research_only_member_snapshot_missing", True, None
    try:
        stale_days = int((pd.to_datetime(requested_date) - pd.to_datetime(effective_date)).days)
    except (TypeError, ValueError, OverflowError):
        stale_days = None
    if status == "earliest_anchor_proxy":
        return "research_only_member_snapshot_proxy", True, stale_days
    if stale_days is not None and stale_days > 7:
        return "research_only_member_snapshot_stale", True, stale_days
    return "research_only_recent_member_snapshot", False, stale_days


def _day_status_meta(
    *,
    as_of_date: str,
    status: str,
    member_day: str,
    proxy_used: bool,
    claim_boundary: str,
) -> dict[str, Any]:
    return {
        "as_of_date": as_of_date,
        "status": status,
        "member_snapshot_effective_date": member_day,
        "member_snapshot_proxy_window_used": proxy_used,
        "claim_boundary": claim_boundary,
    }


def _prepare_member_frame(
    member: pd.DataFrame,
    *,
    type_map: dict[str, dict[str, str]],
    sector_types: set[str],
) -> pd.DataFrame:
    out = member[["ts_code", "con_code"]].dropna().copy()
    out["ts_code"] = out["ts_code"].astype(str)
    out["con_code"] = out["con_code"].astype(str)
    if sector_types:
        out = out[
            out["ts_code"].map(lambda code: (type_map.get(str(code)) or {}).get("sector_type", "") in sector_types)
        ]
    return out


def _prepare_stock_frame(stock: pd.DataFrame, symbol_col: str) -> pd.DataFrame:
    out = stock[[symbol_col, "pct_chg"]].dropna().copy()
    out[symbol_col] = out[symbol_col].astype(str)
    out["pct_chg"] = pd.to_numeric(out["pct_chg"], errors="coerce")
    return out


def _build_sector_daily_map(sector_daily: pd.DataFrame) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(sector_daily, pd.DataFrame) or sector_daily.empty or "ts_code" not in sector_daily.columns:
        return out
    pct_col = "pct_change" if "pct_change" in sector_daily.columns else ("pct_chg" if "pct_chg" in sector_daily.columns else "")
    keep_cols = ["ts_code"] + ([pct_col] if pct_col else [])
    tmp = sector_daily[keep_cols].copy()
    tmp["ts_code"] = tmp["ts_code"].astype(str)
    for _, row in tmp.iterrows():
        out[str(row.get("ts_code") or "")] = {
            "sector_pct_change": _safe_float(row.get(pct_col)) if pct_col else None,
        }
    return out


def _build_sector_breadth_rows(
    *,
    joined: pd.DataFrame,
    as_of_date: str,
    min_members: int,
    type_map: dict[str, dict[str, str]],
    sector_daily_map: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sector_code, group in joined.groupby("ts_code", sort=False):
        pct = pd.to_numeric(group["pct_chg"], errors="coerce")
        valid = pct.dropna()
        valid_count = int(len(valid))
        if valid_count < int(min_members):
            continue
        up_count = int((valid > 0.0).sum())
        down_count = int((valid < 0.0).sum())
        flat_count = int((valid == 0.0).sum())
        info = type_map.get(str(sector_code)) or {}
        rows.append(
            {
                "as_of_date": as_of_date,
                "sector_code": str(sector_code),
                "sector_name": str(info.get("sector_name") or ""),
                "sector_type": str(info.get("sector_type") or ""),
                "member_count": int(len(group)),
                "valid_member_count": valid_count,
                "up_count": up_count,
                "down_count": down_count,
                "flat_count": flat_count,
                "breadth_ind": float(up_count / valid_count) if valid_count > 0 else None,
                "sector_pct_change": (sector_daily_map.get(str(sector_code)) or {}).get("sector_pct_change"),
            }
        )
    return rows


def _build_day_rows(
    *,
    raw_root: Path,
    as_of_date: str,
    min_members: int,
    sector_types: set[str],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    member_day, member_path, member_status = _resolve_effective_snapshot(
        raw_root / "sector" / "ths_member",
        "ths_member_",
        as_of_date,
    )
    type_map, index_snapshot = _load_sector_type_map(raw_root, as_of_date)
    stock_path = raw_root / "stock" / "stock_daily" / "daily" / f"{as_of_date}_stock_daily.csv"
    sector_path = raw_root / "sector" / "ths_daily" / "daily" / f"{as_of_date}_ths_daily.csv"
    member = _read_csv(member_path)
    stock = _read_csv(stock_path)
    sector_daily = _read_csv(sector_path)
    claim_boundary, proxy_used, staleness_days = _member_claim_boundary(
        requested_date=as_of_date,
        effective_date=member_day,
        status=member_status,
    )

    if member.empty or stock.empty or not {"ts_code", "con_code"}.issubset(member.columns):
        return pd.DataFrame(), _day_status_meta(
            as_of_date=as_of_date,
            status="missing_inputs",
            member_day=member_day,
            proxy_used=proxy_used,
            claim_boundary=claim_boundary,
        )
    symbol_col = "symbol" if "symbol" in stock.columns else ("ts_code" if "ts_code" in stock.columns else "")
    if not symbol_col or "pct_chg" not in stock.columns:
        return pd.DataFrame(), _day_status_meta(
            as_of_date=as_of_date,
            status="missing_stock_daily_columns",
            member_day=member_day,
            proxy_used=proxy_used,
            claim_boundary=claim_boundary,
        )

    member = _prepare_member_frame(member, type_map=type_map, sector_types=sector_types)
    stock = _prepare_stock_frame(stock, symbol_col)
    joined = member.merge(stock, left_on="con_code", right_on=symbol_col, how="left")
    if joined.empty:
        return pd.DataFrame(), _day_status_meta(
            as_of_date=as_of_date,
            status="empty_join",
            member_day=member_day,
            proxy_used=proxy_used,
            claim_boundary=claim_boundary,
        )

    rows = _build_sector_breadth_rows(
        joined=joined,
        as_of_date=as_of_date,
        min_members=min_members,
        type_map=type_map,
        sector_daily_map=_build_sector_daily_map(sector_daily),
    )

    meta = {
        "as_of_date": as_of_date,
        "status": "ready" if rows else "empty_result",
        "member_snapshot_status": member_status,
        "member_snapshot_effective_date": member_day,
        "member_snapshot_path": str(member_path or "").replace("\\", "/"),
        "member_snapshot_staleness_days": staleness_days,
        "member_snapshot_proxy_window_used": proxy_used,
        "claim_boundary": claim_boundary,
        "stock_daily_path": str(stock_path).replace("\\", "/"),
        "sector_daily_path": str(sector_path).replace("\\", "/"),
        "index_snapshot": index_snapshot,
    }
    return pd.DataFrame(rows), meta


def build_s5_sector_breadth_ind_dry_run(
    *,
    raw_root: Path,
    dates: list[str],
    top_k: int,
    min_members: int,
    sector_type: str,
    rolling_lookback: int = 5,
) -> dict[str, Any]:
    requested_dates = [_normalize_yyyymmdd(day) for day in dates]
    requested_dates = [day for day in requested_dates if day]
    if not requested_dates:
        requested_dates = _latest_stock_daily_dates(raw_root, limit=2)
    window_days = _window_dates(raw_root, requested_dates, lookback=max(5, int(rolling_lookback)))
    sector_types = {str(sector_type).strip().upper()} if str(sector_type or "").strip().lower() != "all" else set()

    frames: list[pd.DataFrame] = []
    meta_by_day: dict[str, dict[str, Any]] = {}
    for day in window_days:
        frame, meta = _build_day_rows(
            raw_root=raw_root,
            as_of_date=day,
            min_members=int(min_members),
            sector_types=sector_types,
        )
        if not frame.empty:
            frames.append(frame)
        meta_by_day[day] = meta
    all_rows = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if not all_rows.empty:
        all_rows = all_rows.sort_values(["sector_code", "as_of_date"]).copy()
        all_rows["breadth_ind_3d"] = all_rows.groupby("sector_code")["breadth_ind"].transform(
            lambda s: _rolling_mean(s, window=3)
        )
        all_rows["breadth_ind_5d"] = all_rows.groupby("sector_code")["breadth_ind"].transform(
            lambda s: _rolling_mean(s, window=5)
        )
        all_rows["breadth_ind_trend_3v5"] = all_rows["breadth_ind_3d"] - all_rows["breadth_ind_5d"]

    reports: list[dict[str, Any]] = []
    for day in requested_dates:
        day_rows = all_rows.loc[all_rows["as_of_date"] == day].copy() if not all_rows.empty else pd.DataFrame()
        day_rows = day_rows.sort_values(["breadth_ind", "valid_member_count"], ascending=[False, False])
        top_rows = day_rows.head(int(top_k))
        bottom_rows = day_rows.sort_values(["breadth_ind", "valid_member_count"], ascending=[True, False]).head(int(top_k))
        meta = dict(meta_by_day.get(day) or {})
        reports.append(
            {
                **meta,
                "sector_type_filter": str(sector_type),
                "min_members": int(min_members),
                "sector_count": int(len(day_rows)),
                "top": _records_for_output(top_rows),
                "bottom": _records_for_output(bottom_rows),
            }
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": _utc_now_iso(),
        "facts_only": True,
        "research_only": True,
        "no_behavior_change": True,
        "formal_consumers_allowed": False,
        "write_scope": "no_write_by_default",
        "inputs": {
            "raw_root": str(raw_root).replace("\\", "/"),
            "requested_dates": requested_dates,
            "window_dates_used_for_rolling": window_days,
            "top_k": int(top_k),
            "min_members": int(min_members),
            "sector_type": str(sector_type),
        },
        "contract": {
            "allowed_use": [
                "research_only_recent_window_diagnostic",
                "manual_review_of_sector_internal_breadth",
                "candidate_signal_triage",
            ],
            "must_not_read_as": [
                "governed_reference",
                "formal_selector_feature",
                "rl_observation_input",
                "trading_plan_cap_factor",
                "order_or_position_gate",
                "weekly_or_brief_formal_latest",
            ],
            "required_fields_if_promoted_later": [
                "member_snapshot_effective_date",
                "member_snapshot_proxy_window_used",
                "member_snapshot_staleness_days",
                "claim_boundary",
                "governed_reference_candidate_rows",
            ],
        },
        "date_reports": reports,
    }


def _records_for_output(frame: pd.DataFrame) -> list[dict[str, Any]]:
    if frame.empty:
        return []
    fields = [
        "sector_code",
        "sector_name",
        "sector_type",
        "member_count",
        "valid_member_count",
        "up_count",
        "down_count",
        "flat_count",
        "breadth_ind",
        "breadth_ind_3d",
        "breadth_ind_5d",
        "breadth_ind_trend_3v5",
        "sector_pct_change",
    ]
    rows: list[dict[str, Any]] = []
    for _, row in frame[fields].iterrows():
        out_row: dict[str, Any] = {}
        for key in fields:
            value = row.get(key)
            if pd.isna(value):
                out_row[key] = None
            elif key.startswith("breadth") or key == "sector_pct_change":
                out_row[key] = _safe_float(value)
            elif key in {"member_count", "valid_member_count", "up_count", "down_count", "flat_count"}:
                numeric = _safe_float(value)
                out_row[key] = int(numeric) if numeric is not None else None
            else:
                out_row[key] = str(value)
        rows.append(out_row)
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description="S5 sector breadth_ind research-only dry-run.")
    parser.add_argument("--raw-root", default=str(DEFAULT_RAW_ROOT), help="unified raw 根目录")
    parser.add_argument("--dates", default="", help="逗号分隔 YYYYMMDD；为空默认取最近 2 个 stock_daily 日期")
    parser.add_argument("--top-k", type=int, default=20)
    parser.add_argument("--min-members", type=int, default=10)
    parser.add_argument("--sector-type", default="I", help="默认只看 I 型行业板块；传 all 则不过滤")
    parser.add_argument("--output", default="", help="可选：显式写入 JSON；为空只打印 stdout")
    args = parser.parse_args()

    payload = build_s5_sector_breadth_ind_dry_run(
        raw_root=Path(args.raw_root),
        dates=[item.strip() for item in str(args.dates or "").split(",") if item.strip()],
        top_k=int(args.top_k),
        min_members=int(args.min_members),
        sector_type=str(args.sector_type or "I"),
    )
    if str(args.output or "").strip():
        output_path = Path(str(args.output).strip())
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload["artifacts"] = {"output": str(output_path).replace("\\", "/")}
    output_text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if str(args.output or "").strip():
        output_path.write_text(output_text, encoding="utf-8")
    print(output_text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
