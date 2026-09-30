"""
文件路径：zservices/data/core/cyq_perf_completeness.py
文件名：cyq_perf_completeness.py
文件职责：统一判定 cyq_perf 日快照相对基础股票池的覆盖完整性。
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Iterable, TypedDict

import pandas as pd


CYQ_PERF_MIN_BASE_POOL_COVERAGE = 0.90
CYQ_PERF_BJ_START_DATE = "20211115"
_CYQ_CODE_RE = re.compile(r"^\d{6}\.(?:SH|SZ|BJ)$", re.IGNORECASE)


class CyqPerfCompleteness(TypedDict):
    status: str
    reference_count: int
    observed_count: int
    overlap_count: int
    duplicate_count: int
    invalid_count: int
    coverage_ratio: float
    expected_exchanges: list[str]
    observed_exchanges: list[str]
    missing_exchanges: list[str]


def _normalize_codes(values: Iterable[object]) -> list[str]:
    return [
        value
        for value in (str(item).strip() for item in values)
        if value and value.lower() != "nan"
    ]


def _exchange_codes(values: Iterable[str], *, trade_date: str | None = None) -> set[str]:
    exchanges = {
        match.group(1).upper()
        for value in values
        if (match := re.search(r"\.([A-Za-z]{2})$", value))
        and match.group(1).upper() in {"SH", "SZ", "BJ"}
    }
    # Beijing exchange data cannot be expected before its historical start;
    # the current stock pool is intentionally reused for the reference list.
    if trade_date and str(trade_date).replace("-", "") < CYQ_PERF_BJ_START_DATE:
        exchanges.discard("BJ")
    return exchanges


def _eligible_expected_codes(values: Iterable[str], *, trade_date: str | None = None) -> list[str]:
    if not trade_date or str(trade_date).replace("-", "") >= CYQ_PERF_BJ_START_DATE:
        return list(values)
    return [value for value in values if not value.upper().endswith(".BJ")]


def assess_cyq_perf_codes(
    *,
    observed_codes: Iterable[object],
    expected_symbols: Iterable[object] | None = None,
    expected_count: int | None = None,
    trade_date: str | None = None,
) -> CyqPerfCompleteness:
    raw_observed = list(observed_codes)
    observed = _normalize_codes(raw_observed)
    observed_set = set(observed)
    expected = _eligible_expected_codes(
        _normalize_codes(expected_symbols or []),
        trade_date=trade_date,
    )
    reference_count = len(set(expected)) if expected else int(expected_count or 0)
    overlap_count = (
        len(observed_set.intersection(expected))
        if expected
        else min(len(observed_set), reference_count)
    )
    duplicate_count = max(0, len(observed) - len(observed_set))
    invalid_count = max(0, len(raw_observed) - len(observed)) + sum(
        1 for value in observed if not _CYQ_CODE_RE.fullmatch(value)
    )
    expected_exchanges = _exchange_codes(expected, trade_date=trade_date)
    if not expected_exchanges and expected_count:
        expected_exchanges = {"SH", "SZ"}
        if not trade_date or str(trade_date).replace("-", "") >= CYQ_PERF_BJ_START_DATE:
            expected_exchanges.add("BJ")
    observed_exchanges = _exchange_codes(observed, trade_date=trade_date)
    missing_exchanges = sorted(expected_exchanges - observed_exchanges)
    if reference_count <= 0:
        status = "reference_missing"
        coverage_ratio = 0.0
    else:
        coverage_ratio = overlap_count / reference_count
        if expected:
            status = (
                "complete"
                if coverage_ratio >= CYQ_PERF_MIN_BASE_POOL_COVERAGE
                and duplicate_count == 0
                and invalid_count == 0
                and not missing_exchanges
                else "partial"
            )
        else:
            # A persisted count is useful for diagnostics, but cannot prove that
            # the observed symbols belong to the current base pool.
            status = (
                "partial"
                if duplicate_count or invalid_count or missing_exchanges
                else "count_only"
            )
    return {
        "status": status,
        "reference_count": reference_count,
        "observed_count": len(observed_set),
        "overlap_count": overlap_count,
        "duplicate_count": duplicate_count,
        "invalid_count": invalid_count,
        "coverage_ratio": round(coverage_ratio, 6),
        "expected_exchanges": sorted(expected_exchanges),
        "observed_exchanges": sorted(observed_exchanges),
        "missing_exchanges": missing_exchanges,
    }


def assess_cyq_perf_frame(
    *,
    frame: pd.DataFrame,
    expected_symbols: Iterable[object] | None = None,
    expected_count: int | None = None,
    trade_date: str | None = None,
) -> CyqPerfCompleteness:
    if "ts_code" not in frame.columns:
        return {
            "status": "invalid",
            "reference_count": int(expected_count or 0),
            "observed_count": 0,
            "overlap_count": 0,
            "duplicate_count": 0,
            "invalid_count": int(len(frame)),
            "coverage_ratio": 0.0,
            "expected_exchanges": [],
            "observed_exchanges": [],
            "missing_exchanges": [],
        }
    return assess_cyq_perf_codes(
        observed_codes=frame["ts_code"].tolist(),
        expected_symbols=expected_symbols,
        expected_count=expected_count,
        trade_date=trade_date,
    )


def assess_cyq_perf_file(
    *,
    path: Path,
    expected_symbols: Iterable[object] | None = None,
    expected_count: int | None = None,
    trade_date: str | None = None,
) -> CyqPerfCompleteness:
    try:
        frame = pd.read_csv(path)
    except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError):
        return {
            "status": "invalid",
            "reference_count": int(expected_count or 0),
            "observed_count": 0,
            "overlap_count": 0,
            "duplicate_count": 0,
            "invalid_count": 0,
            "coverage_ratio": 0.0,
            "expected_exchanges": [],
            "observed_exchanges": [],
            "missing_exchanges": [],
        }
    return assess_cyq_perf_frame(
        frame=frame,
        expected_symbols=expected_symbols,
        expected_count=expected_count,
        trade_date=trade_date,
    )


def cyq_perf_completeness_error(*, trade_date: str, result: CyqPerfCompleteness) -> str:
    return (
        "incomplete cyq_perf base-pool coverage: "
        f"{trade_date}; status={result['status']}; "
        f"coverage={result['coverage_ratio']:.4f}; "
        f"observed={result['observed_count']}; reference={result['reference_count']}; "
        f"overlap={result['overlap_count']}; "
        f"duplicates={result['duplicate_count']}; invalid={result['invalid_count']}; "
        f"missing_exchanges={','.join(result['missing_exchanges']) or '-'}"
    )
