"""
文件路径：zservices/preflight/d1_observation_preflight_service.py
文件名：d1_observation_preflight_service.py
文件职责：
- 为 D1 训练提供 observation 级 preflight；
- 负责选择"多源都齐的最新交易日（latest_complete_trade_date）"；
- 若板块资金流 / 筹码特征 / trade_date / ts_code 真实冲突，必须 fail-closed；
- 周中新增板块尚未进入最近一次全量板块快照时，按当时可得信息缺省，不得拖旧全市场交易日。
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Protocol, TypedDict, cast

import pandas as pd

from config.path_manager import PathManager
from share.utils.tradability_snapshot_loaders import load_suspend_snapshot
from zinfra.persistence.unified_data_manager import get_local_unified_data_manager

RUNTIME_DIR = Path("runtime_data")
OUT_LAST = RUNTIME_DIR / "d1_observation_preflight_last.json"
OUT_HIST_DIR = RUNTIME_DIR / "d1_observation_preflight_history"

_DATE_BASED_SOURCES: dict[str, tuple[str, str]] = {
    "moneyflow": ("fund/moneyflow", r"^(\d{8})_moneyflow\.csv$"),
    "ths_daily": ("sector/ths_daily/daily", r"^(\d{8})_ths_daily\.csv$"),
    "moneyflow_ind_ths": ("sector/moneyflow_ind_ths/daily", r"^(\d{8})_moneyflow_ind_ths\.csv$"),
    "moneyflow_cnt_ths": ("sector/moneyflow_cnt_ths/daily", r"^(\d{8})_moneyflow_cnt_ths\.csv$"),
}
_DATE_SOURCE_TO_REQUIRED_DATASET_KEY: dict[str, str] = {
    "moneyflow": "fund_flow_snapshot",
    "ths_daily": "ths_daily_snapshot",
    "moneyflow_ind_ths": "ths_industry_moneyflow_snapshot",
    "moneyflow_cnt_ths": "ths_concept_moneyflow_snapshot",
}
_REQUIRED_CYQ_COLS: tuple[str, ...] = ("winner_rate", "cost_15pct", "cost_50pct", "cost_85pct")

JsonObject = dict[str, object]


class D1ObservationPreflightReport(TypedDict, total=False):
    status: str
    reason: str
    facts_only: bool
    source: str
    as_of_date: str | None
    symbols_count: int
    symbols_preview: list[str]
    required_sources: list[str]
    latest_complete_trade_date: str | None
    latest_date_based_complete_trade_date: str | None
    latest_complete_trade_date_resolution_status: str | None
    source_latest_dates: JsonObject
    date_based_sources_missing_as_of: list[str]
    required_window_start_trade_date: str | None
    required_window_end_trade_date: str | None
    required_window_open_days: int
    date_based_source_missing_required_dates: dict[str, list[str]]
    cyq_missing_symbols_count: int
    cyq_missing_symbols_sample: list[str]
    cyq_missing_columns_by_symbol: dict[str, list[str]]
    cyq_missing_trade_dates_by_symbol: dict[str, list[str]]
    cyq_suspend_exempt_symbol_count: int
    cyq_suspend_exempt_symbols_sample: list[str]
    cyq_tradability_context_missing_symbols_sample: list[str]
    sector_mapping: JsonObject
    auto_repair_hints: JsonObject


class _SectorDataManager(Protocol):
    def load_sector_index(self) -> pd.DataFrame: ...

    def load_sector_moneyflow_ind(self, *, start_date: str, end_date: str) -> pd.DataFrame: ...

    def load_sector_moneyflow_cnt(self, *, start_date: str, end_date: str) -> pd.DataFrame: ...


def _normalize_yyyymmdd(value: str | None) -> str | None:
    s = str(value or "").strip()
    if not s:
        return None
    if len(s) == 10 and s[4] == "-" and s[7] == "-":
        s = s.replace("-", "")
    if len(s) == 8 and s.isdigit():
        return s
    return None


def _safe_write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _json_object(value: object) -> JsonObject:
    return cast(JsonObject, value) if isinstance(value, dict) else {}


def _pick_stock_daily_symbol_file(*, raw_root: Path, symbol: str) -> Path | None:
    sym = str(symbol or "").strip()
    if not sym:
        return None
    p1 = raw_root / "stock" / "stock_daily" / "symbol" / f"{sym}_stock_daily.csv"
    if p1.exists():
        return p1
    p2 = raw_root / "stock" / "daily" / f"{sym}_daily.csv"
    if p2.exists():
        return p2
    return None


def _load_stock_trade_dates(
    *,
    raw_root: Path,
    symbol: str,
    start_date: str,
    end_date: str,
) -> set[str]:
    fp = _pick_stock_daily_symbol_file(raw_root=raw_root, symbol=symbol)
    if fp is None or not fp.exists():
        return set()
    try:
        header = pd.read_csv(fp, nrows=0)
        cols = {str(c).strip() for c in header.columns}
        date_col = "trade_date" if "trade_date" in cols else ("date" if "date" in cols else None)
        if date_col is None:
            return set()
        df = pd.read_csv(fp, usecols=[date_col])
    except (OSError, ValueError, TypeError):
        return set()
    if df is None or df.empty or date_col not in df.columns:
        return set()
    out: set[str] = set()
    start_yyyymmdd = _normalize_yyyymmdd(start_date) or ""
    end_yyyymmdd = _normalize_yyyymmdd(end_date) or ""
    for raw in df[date_col].astype(str).tolist():
        td = _normalize_yyyymmdd(raw)
        if not td:
            continue
        if start_yyyymmdd and td < start_yyyymmdd:
            continue
        if end_yyyymmdd and td > end_yyyymmdd:
            continue
        out.add(td)
    return out


def _scan_date_based_dates(*, raw_root: Path, rel_dir: str, filename_regex: str, as_of_yyyymmdd: str) -> list[str]:
    dir_path = raw_root / rel_dir
    if not dir_path.exists():
        return []
    pat = re.compile(filename_regex)
    out: list[str] = []
    for fp in sorted(dir_path.glob("*.csv")):
        m = pat.match(fp.name)
        if not m:
            continue
        td = str(m.group(1))
        if td <= as_of_yyyymmdd:
            out.append(td)
    return sorted(set(out))


def resolve_latest_date_based_complete_trade_date() -> str | None:
    """Return the latest date present in every required date-based source."""
    raw_root = PathManager().get_data_dir("raw")
    common_dates: set[str] | None = None
    for rel_dir, filename_regex in _DATE_BASED_SOURCES.values():
        dates = _scan_date_based_dates(
            raw_root=raw_root,
            rel_dir=rel_dir,
            filename_regex=filename_regex,
            as_of_yyyymmdd="99991231",
        )
        date_set = set(dates)
        common_dates = date_set if common_dates is None else common_dates & date_set
    return max(common_dates) if common_dates else None


def _normalize_sector_code(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, (str, bytes, int, float, bool, datetime)) and bool(pd.isna(value)):
        return None
    s = str(value or "").strip()
    if not s:
        return None
    if s.lower() in {"nan", "none", "null"}:
        return None
    return s


def _collect_sector_codes(values: object) -> tuple[set[str], int, list[str]]:
    codes: set[str] = set()
    invalid_count = 0
    invalid_sample: list[str] = []
    iterable = list(values) if isinstance(values, Iterable) and not isinstance(values, (str, bytes)) else []
    for raw in iterable:
        code = _normalize_sector_code(raw)
        if code is None:
            invalid_count += 1
            if len(invalid_sample) < 10:
                invalid_sample.append(str(raw))
            continue
        codes.add(code)
    return codes, invalid_count, invalid_sample


def _check_sector_mapping_for_trade_date(
    *,
    udm: _SectorDataManager,
    trade_date: str,
) -> tuple[bool, list[str], JsonObject]:
    index_df = udm.load_sector_index()
    ind_df = udm.load_sector_moneyflow_ind(start_date=trade_date, end_date=trade_date)
    cnt_df = udm.load_sector_moneyflow_cnt(start_date=trade_date, end_date=trade_date)
    diag: JsonObject = {
        "trade_date": str(trade_date),
        "index_rows": int(len(index_df)) if isinstance(index_df, pd.DataFrame) else 0,
        "industry_rows": int(len(ind_df)) if isinstance(ind_df, pd.DataFrame) else 0,
        "concept_rows": int(len(cnt_df)) if isinstance(cnt_df, pd.DataFrame) else 0,
        "industry_ignored_invalid_ts_code_count": 0,
        "industry_ignored_invalid_ts_code_sample": [],
        "concept_ignored_invalid_ts_code_count": 0,
        "concept_ignored_invalid_ts_code_sample": [],
    }

    try:
        if not index_df.empty and {"ts_code", "type"}.issubset(set(index_df.columns)):
            index_map = {
                str(ts).strip(): str(tp).strip().upper()
                for ts, tp in index_df[["ts_code", "type"]].dropna().itertuples(index=False, name=None)
            }
            diag["index_map_size"] = int(len(index_map))
            ind_codes, ind_invalid_count, ind_invalid_sample = _collect_sector_codes(
                ind_df.get("ts_code") if isinstance(ind_df, pd.DataFrame) and "ts_code" in ind_df.columns else []
            )
            cnt_codes, cnt_invalid_count, cnt_invalid_sample = _collect_sector_codes(
                cnt_df.get("ts_code") if isinstance(cnt_df, pd.DataFrame) and "ts_code" in cnt_df.columns else []
            )
            diag["industry_ignored_invalid_ts_code_count"] = int(ind_invalid_count)
            diag["industry_ignored_invalid_ts_code_sample"] = list(ind_invalid_sample)
            diag["concept_ignored_invalid_ts_code_count"] = int(cnt_invalid_count)
            diag["concept_ignored_invalid_ts_code_sample"] = list(cnt_invalid_sample)
            # Daily money-flow facts can introduce a new sector before the weekly
            # global index snapshot. Only a known code with a conflicting type is
            # corrupt input; an unknown code was not available to that day's
            # member snapshot and must not invalidate every stock observation.
            ind_conflicts = [
                code for code in sorted(ind_codes) if code in index_map and index_map.get(code) != "I"
            ]
            cnt_conflicts = [
                code for code in sorted(cnt_codes) if code in index_map and index_map.get(code) != "N"
            ]
            conflicting_sector_codes = list(ind_conflicts[:10]) + list(cnt_conflicts[:10])
            return (not ind_conflicts and not cnt_conflicts), conflicting_sector_codes, diag
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        diag["error"] = str(exc)
        pass
    return False, [], diag


def _build_auto_repair_hints(
    *,
    reason: str,
    as_of_yyyymmdd: str,
    source_latest_dates: Mapping[str, object],
    cyq_missing_symbols: list[str],
    cyq_missing_columns_by_symbol: dict[str, list[str]],
    missing_sector_codes: list[str] | None = None,
    missing_required_dates_by_source: Mapping[str, list[str]] | None = None,
) -> JsonObject:
    missing_date_sources_as_of: list[str] = []
    required_keys: list[str] = []
    for source_name, latest in (source_latest_dates or {}).items():
        latest_yyyymmdd = _normalize_yyyymmdd(str(latest) if latest is not None else None)
        if not latest_yyyymmdd or latest_yyyymmdd < as_of_yyyymmdd:
            missing_date_sources_as_of.append(str(source_name))
            dataset_key = _DATE_SOURCE_TO_REQUIRED_DATASET_KEY.get(str(source_name))
            if dataset_key:
                required_keys.append(dataset_key)

    missing_required_dates_by_source = missing_required_dates_by_source or {}
    target_trade_dates: set[str] = set()
    for source_name, missing_dates in missing_required_dates_by_source.items():
        if not missing_dates:
            continue
        missing_date_sources_as_of.append(str(source_name))
        dataset_key = _DATE_SOURCE_TO_REQUIRED_DATASET_KEY.get(str(source_name))
        if dataset_key:
            required_keys.append(dataset_key)
        target_trade_dates.update(str(day) for day in missing_dates if str(day).strip())

    required_keys = sorted(set(required_keys))
    missing_date_sources_as_of = sorted(set(missing_date_sources_as_of))
    missing_sector_codes = [str(x).strip() for x in (missing_sector_codes or []) if str(x).strip()]
    manual_reasons: list[str] = []
    manual_investigation: JsonObject = {
        "required": False,
        "reasons": manual_reasons,
    }

    hints: JsonObject = {
        "reason": str(reason or ""),
        "required_open_day_repair": {
            "eligible": bool(required_keys),
            "dataset_keys": list(required_keys),
            "source_names": list(missing_date_sources_as_of),
            "target_trade_date": str(as_of_yyyymmdd),
            "target_trade_dates": sorted(target_trade_dates),
        },
        "cyq_history_bootstrap": {
            "eligible": bool(cyq_missing_symbols),
            "symbols_count": int(len(cyq_missing_symbols)),
            "symbols_sample": list(cyq_missing_symbols[:10]),
        },
        "manual_investigation": manual_investigation,
    }

    if bool(cyq_missing_columns_by_symbol):
        manual_investigation["required"] = True
        manual_reasons.append("cyq_required_columns_missing")
    if bool(missing_sector_codes):
        manual_investigation["required"] = True
        manual_reasons.append("sector_type_mapping_failed")
        manual_investigation["missing_sector_codes_sample"] = list(missing_sector_codes[:10])
    if str(reason or "") == "cyq_perf_not_aligned" and not cyq_missing_symbols and not bool(cyq_missing_columns_by_symbol):
        manual_investigation["required"] = True
        manual_reasons.append("cyq_trade_date_alignment_gap")
    if str(reason or "") == "cyq_tradability_context_missing":
        manual_investigation["required"] = True
        manual_reasons.append("cyq_tradability_context_missing")

    return hints


def run_d1_observation_preflight(
    *,
    symbols: list[str] | tuple[str, ...],
    as_of_date: str,
    required_trade_dates: list[str] | tuple[str, ...] | None = None,
    write_report: bool = True,
) -> D1ObservationPreflightReport:
    as_of_yyyymmdd = _normalize_yyyymmdd(as_of_date)
    required_window_dates = sorted(
        {
            day
            for value in (required_trade_dates or [])
            if (day := _normalize_yyyymmdd(str(value))) is not None
            and (as_of_yyyymmdd is None or day <= as_of_yyyymmdd)
        }
    )
    clean_symbols = []
    seen: set[str] = set()
    for item in symbols or []:
        sym = str(item or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        clean_symbols.append(sym)

    source_latest_dates_payload: JsonObject = {}
    payload: D1ObservationPreflightReport = {
        "status": "blocked",
        "reason": "unknown",
        "facts_only": True,
        "source": "zservices.preflight.d1_observation_preflight_service",
        "as_of_date": as_of_yyyymmdd,
        "symbols_count": int(len(clean_symbols)),
        "symbols_preview": list(clean_symbols[:10]),
        "required_sources": ["moneyflow", "ths_daily", "moneyflow_ind_ths", "moneyflow_cnt_ths", "cyq_perf"],
        "latest_complete_trade_date": None,
        "latest_date_based_complete_trade_date": None,
        "latest_complete_trade_date_resolution_status": None,
        "source_latest_dates": source_latest_dates_payload,
        "date_based_sources_missing_as_of": [],
        "required_window_start_trade_date": required_window_dates[0] if required_window_dates else None,
        "required_window_end_trade_date": required_window_dates[-1] if required_window_dates else None,
        "required_window_open_days": len(required_window_dates),
        "date_based_source_missing_required_dates": {},
        "cyq_missing_symbols_count": 0,
        "cyq_missing_symbols_sample": [],
        "cyq_missing_columns_by_symbol": {},
        "cyq_missing_trade_dates_by_symbol": {},
        "cyq_suspend_exempt_symbol_count": 0,
        "cyq_suspend_exempt_symbols_sample": [],
        "cyq_tradability_context_missing_symbols_sample": [],
        "sector_mapping": {},
        "auto_repair_hints": {},
    }

    if not as_of_yyyymmdd:
        payload["reason"] = "invalid_as_of_date"
        if write_report:
            _write_report(payload)
        return payload
    if not clean_symbols:
        payload["reason"] = "empty_symbols"
        if write_report:
            _write_report(payload)
        return payload

    pm = PathManager()
    raw_root = pm.get_data_dir("raw")

    source_dates: dict[str, list[str]] = {}
    for source_name, (rel_dir, filename_regex) in _DATE_BASED_SOURCES.items():
        dates = _scan_date_based_dates(
            raw_root=raw_root,
            rel_dir=rel_dir,
            filename_regex=filename_regex,
            as_of_yyyymmdd=as_of_yyyymmdd,
        )
        source_dates[source_name] = dates
        source_latest_dates_payload[source_name] = dates[-1] if dates else None
    source_latest_dates = source_latest_dates_payload
    missing_date_sources: list[str] = []
    for source_name, latest in source_latest_dates.items():
        latest_yyyymmdd = _normalize_yyyymmdd(str(latest) if latest is not None else None)
        if not latest_yyyymmdd or latest_yyyymmdd < as_of_yyyymmdd:
            missing_date_sources.append(str(source_name))
    payload["date_based_sources_missing_as_of"] = sorted(missing_date_sources)

    missing_required_dates_by_source = {
        source_name: [day for day in required_window_dates if day not in set(dates)]
        for source_name, dates in source_dates.items()
    }
    payload["date_based_source_missing_required_dates"] = missing_required_dates_by_source
    if any(missing_required_dates_by_source.values()):
        payload["reason"] = "date_based_sources_incomplete_in_required_window"
        payload["auto_repair_hints"] = _build_auto_repair_hints(
            reason=str(payload["reason"]),
            as_of_yyyymmdd=as_of_yyyymmdd,
            source_latest_dates=source_latest_dates,
            cyq_missing_symbols=[],
            cyq_missing_columns_by_symbol={},
            missing_required_dates_by_source=missing_required_dates_by_source,
        )
        if write_report:
            _write_report(payload)
        return payload

    common_dates: set[str] | None = None
    for dates in source_dates.values():
        date_set = set(dates)
        common_dates = date_set if common_dates is None else (common_dates & date_set)
    common_dates_sorted = sorted(common_dates) if common_dates else []
    latest_date_based_complete = common_dates_sorted[-1] if common_dates_sorted else None
    payload["latest_date_based_complete_trade_date"] = latest_date_based_complete

    if not latest_date_based_complete:
        payload["reason"] = "no_latest_complete_trade_date"
        payload["auto_repair_hints"] = _build_auto_repair_hints(
            reason=str(payload["reason"]),
            as_of_yyyymmdd=as_of_yyyymmdd,
            source_latest_dates=source_latest_dates,
            cyq_missing_symbols=[],
            cyq_missing_columns_by_symbol={},
        )
        if write_report:
            _write_report(payload)
        return payload

    udm = get_local_unified_data_manager()
    cyq_missing_symbols: list[str] = []
    cyq_missing_columns_by_symbol: dict[str, list[str]] = {}
    cyq_missing_trade_dates_by_symbol: dict[str, list[str]] = {}
    earliest_common = common_dates_sorted[0]
    latest_common = latest_date_based_complete
    cyq_start_date = required_window_dates[0] if required_window_dates else earliest_common
    cyq_dates_by_symbol: dict[str, set[str]] = {}
    stock_trade_dates_by_symbol: dict[str, set[str]] = {}
    latest_complete_suspend_exempt_symbols: list[str] = []
    for sym in clean_symbols:
        stock_trade_dates_by_symbol[sym] = _load_stock_trade_dates(
            raw_root=raw_root,
            symbol=sym,
            start_date=cyq_start_date,
            end_date=latest_common,
        )
        df = udm.load_cyq_perf(symbol=sym, start_date=cyq_start_date, end_date=latest_common)
        if df is None or getattr(df, "empty", True):
            cyq_missing_symbols.append(sym)
            continue
        cols = set(list(getattr(df, "columns", [])))
        missing_cols = [col for col in _REQUIRED_CYQ_COLS if col not in cols]
        if missing_cols:
            cyq_missing_columns_by_symbol[sym] = list(missing_cols)
            continue
        if "trade_date" not in cols:
            cyq_missing_symbols.append(sym)
            continue
        trade_dates = {
            str(x).replace("-", "").strip()
            for x in df["trade_date"].astype(str).tolist()
            if str(x).replace("-", "").strip()
        }
        cyq_dates_by_symbol[sym] = trade_dates

    # A training run supplies its actual market calendar.  In that mode the
    # entire requested date axis is part of the data contract: checking only
    # the latest aligned day can otherwise hide an intermediate cyq gap.
    if required_window_dates and not cyq_missing_symbols and not cyq_missing_columns_by_symbol:
        suspend_cache: dict[str, set[str]] = {}
        for sym in clean_symbols:
            missing_dates: list[str] = []
            for trade_date in required_window_dates:
                if trade_date not in cyq_dates_by_symbol.get(sym, set()):
                    if trade_date not in suspend_cache:
                        suspend_cache[trade_date] = {
                            str(item).strip() for item in load_suspend_snapshot(str(trade_date))
                        }
                    if sym not in suspend_cache[trade_date] and trade_date in stock_trade_dates_by_symbol.get(sym, set()):
                        missing_dates.append(trade_date)
            if missing_dates:
                cyq_missing_trade_dates_by_symbol[sym] = missing_dates
                cyq_missing_symbols.append(sym)
    latest_complete = None
    tradability_context_missing_symbols: list[str] = []

    def _classify_symbol_alignment(symbol: str, trade_date: str) -> str:
        if trade_date in cyq_dates_by_symbol.get(symbol, set()):
            return "aligned"
        if symbol in load_suspend_snapshot(str(trade_date)):
            return "exempt_suspended"
        if trade_date in stock_trade_dates_by_symbol.get(symbol, set()):
            return "missing_cyq"
        return "missing_tradability_context"

    if not cyq_missing_symbols and not cyq_missing_columns_by_symbol:
        probe_date = str(latest_date_based_complete or "")
        probe_unknown: list[str] = []
        for sym in clean_symbols:
            state = _classify_symbol_alignment(sym, probe_date)
            if state == "missing_tradability_context":
                probe_unknown.append(sym)
        if probe_unknown:
            payload["reason"] = "cyq_tradability_context_missing"
            payload["cyq_tradability_context_missing_symbols_sample"] = list(probe_unknown[:10])
            payload["auto_repair_hints"] = _build_auto_repair_hints(
                reason=str(payload["reason"]),
                as_of_yyyymmdd=as_of_yyyymmdd,
                source_latest_dates=source_latest_dates,
                cyq_missing_symbols=[],
                cyq_missing_columns_by_symbol={},
            )
            if write_report:
                _write_report(payload)
            return payload

        for candidate in reversed(common_dates_sorted):
            missing_on_candidate: list[str] = []
            exempt_on_candidate: list[str] = []
            for sym in clean_symbols:
                state = _classify_symbol_alignment(sym, str(candidate))
                if state in ("aligned", "exempt_suspended"):
                    if state == "exempt_suspended":
                        exempt_on_candidate.append(sym)
                    continue
                if state == "missing_tradability_context":
                    tradability_context_missing_symbols.append(sym)
                    missing_on_candidate = []
                    break
                missing_on_candidate.append(sym)
            if missing_on_candidate:
                continue
            if tradability_context_missing_symbols:
                break
            latest_complete = str(candidate)
            latest_complete_suspend_exempt_symbols = list(exempt_on_candidate)
            break

    if latest_complete:
        payload["cyq_suspend_exempt_symbol_count"] = int(len(latest_complete_suspend_exempt_symbols))
        payload["cyq_suspend_exempt_symbols_sample"] = list(latest_complete_suspend_exempt_symbols[:10])
        if str(latest_complete) != str(latest_date_based_complete or ""):
            payload["latest_complete_trade_date_resolution_status"] = "rolled_back_for_cyq_gap"
        elif latest_complete_suspend_exempt_symbols:
            payload["latest_complete_trade_date_resolution_status"] = "exact_date_based_with_suspend_exemption"
        else:
            payload["latest_complete_trade_date_resolution_status"] = "exact_date_based"
        mapping_ok, missing_sector_codes, mapping_diag = _check_sector_mapping_for_trade_date(
            udm=udm,
            trade_date=latest_complete,
        )
        payload["sector_mapping"] = {
            "status": "success" if mapping_ok else "blocked",
            "missing_sector_codes_sample": list(missing_sector_codes[:10]),
            **dict(mapping_diag or {}),
        }
        if not mapping_ok:
            payload["reason"] = "sector_type_mapping_failed"
            payload["auto_repair_hints"] = _build_auto_repair_hints(
                reason=str(payload["reason"]),
                as_of_yyyymmdd=as_of_yyyymmdd,
                source_latest_dates=source_latest_dates,
                cyq_missing_symbols=cyq_missing_symbols,
                cyq_missing_columns_by_symbol=cyq_missing_columns_by_symbol,
                missing_sector_codes=missing_sector_codes,
            )
            if write_report:
                _write_report(payload)
            return payload
        payload["latest_complete_trade_date"] = latest_complete
    else:
        probe_date = str(latest_date_based_complete or "")
        if probe_date:
            probe_missing = [
                sym
                for sym in clean_symbols
                if _classify_symbol_alignment(sym, probe_date) == "missing_cyq"
            ]
            for sym in probe_missing:
                if sym not in cyq_missing_symbols:
                    cyq_missing_symbols.append(sym)
            probe_unknown = [
                sym
                for sym in clean_symbols
                if _classify_symbol_alignment(sym, probe_date) == "missing_tradability_context"
            ]
            if probe_unknown:
                payload["reason"] = "cyq_tradability_context_missing"
                payload["cyq_tradability_context_missing_symbols_sample"] = list(probe_unknown[:10])
                payload["latest_complete_trade_date_resolution_status"] = "blocked_by_tradability_context_gap"
                payload["auto_repair_hints"] = _build_auto_repair_hints(
                    reason=str(payload["reason"]),
                    as_of_yyyymmdd=as_of_yyyymmdd,
                    source_latest_dates=source_latest_dates,
                    cyq_missing_symbols=[],
                    cyq_missing_columns_by_symbol=cyq_missing_columns_by_symbol,
                )
                if write_report:
                    _write_report(payload)
                return payload

    payload["cyq_missing_symbols_count"] = int(len(cyq_missing_symbols))
    payload["cyq_missing_symbols_sample"] = list(cyq_missing_symbols[:10])
    payload["cyq_missing_columns_by_symbol"] = {k: v for k, v in list(cyq_missing_columns_by_symbol.items())[:10]}
    payload["cyq_missing_trade_dates_by_symbol"] = {
        k: list(v) for k, v in list(cyq_missing_trade_dates_by_symbol.items())[:10]
    }
    if cyq_missing_symbols or cyq_missing_columns_by_symbol:
        payload["reason"] = "cyq_perf_not_aligned"
        if not payload.get("latest_complete_trade_date_resolution_status"):
            payload["latest_complete_trade_date_resolution_status"] = "blocked_by_cyq_gap"
        payload["auto_repair_hints"] = _build_auto_repair_hints(
            reason=str(payload["reason"]),
            as_of_yyyymmdd=as_of_yyyymmdd,
            source_latest_dates=source_latest_dates,
            # New-symbol bootstrap skips existing files and cannot repair
            # their intermediate gaps. Keep those in the original gap facts
            # and use the existing manual alignment investigation hint.
            cyq_missing_symbols=[
                sym for sym in cyq_missing_symbols if sym not in cyq_missing_trade_dates_by_symbol
            ],
            cyq_missing_columns_by_symbol=cyq_missing_columns_by_symbol,
        )
        if write_report:
            _write_report(payload)
        return payload

    payload["status"] = "success"
    payload["reason"] = "ok"
    if not payload.get("latest_complete_trade_date_resolution_status"):
        payload["latest_complete_trade_date_resolution_status"] = "exact_date_based"
    payload["auto_repair_hints"] = _build_auto_repair_hints(
        reason=str(payload["reason"]),
        as_of_yyyymmdd=as_of_yyyymmdd,
        source_latest_dates=source_latest_dates,
        cyq_missing_symbols=[],
        cyq_missing_columns_by_symbol={},
    )
    if write_report:
        _write_report(payload)
    return payload


def _write_report(payload: Mapping[str, object]) -> None:
    obj = dict(payload)
    obj["generated_at"] = datetime.now().isoformat(timespec="seconds")
    run_id = uuid.uuid4().hex[:12]
    obj["run_id"] = f"d1_observation_preflight_{run_id}"
    _safe_write_json(OUT_LAST, obj)
    suffix = str(obj.get("as_of_date") or "unknown").replace("-", "")
    _safe_write_json(OUT_HIST_DIR / f"{suffix}_{run_id}_d1_observation_preflight.json", obj)


__all__ = ["run_d1_observation_preflight"]
