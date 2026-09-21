"""
文件路径：zservices/data/core/ths_daily_completeness.py
文件名：ths_daily_completeness.py
文件职责：统一判定 ths_daily 日快照相对 PIT ths_index 参考集合的完整性。
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import TypedDict

import pandas as pd

THS_DAILY_MIN_REFERENCE_COVERAGE = 0.90
_THS_INDEX_FILE_RE = re.compile(r"^ths_index_(\d{8})\.csv$")


class ThsDailyCompleteness(TypedDict):
    status: str
    reference_day: str | None
    reference_count: int
    observed_count: int
    overlap_count: int
    coverage_ratio: float


def _read_unique_codes(path: Path, *, column: str = "ts_code") -> set[str]:
    codes: set[str] = set()
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                code = str(row.get(column) or "").strip()
                if code:
                    codes.add(code)
    except (OSError, UnicodeDecodeError, csv.Error, TypeError, ValueError):
        return set()
    return codes


def resolve_ths_index_reference(
    *,
    data_root: Path,
    trade_date: str,
) -> tuple[str | None, set[str]]:
    """读取目标日当时可得的最新 ths_index 代码集合，禁止使用未来快照。"""
    target_day = str(trade_date).replace("-", "")[:8]
    index_root = data_root / "sector" / "ths_index"
    candidates: list[tuple[str, Path]] = []
    if index_root.exists():
        for path in index_root.glob("ths_index_*.csv"):
            match = _THS_INDEX_FILE_RE.match(path.name)
            if match and match.group(1) <= target_day:
                candidates.append((match.group(1), path))
    for reference_day, path in sorted(candidates, reverse=True):
        codes = _read_unique_codes(path)
        if codes:
            return reference_day, codes
    return None, set()


def assess_ths_daily_codes(
    *,
    data_root: Path,
    trade_date: str,
    observed_codes: set[str],
) -> ThsDailyCompleteness:
    reference_day, reference_codes = resolve_ths_index_reference(
        data_root=data_root,
        trade_date=trade_date,
    )
    if not reference_codes:
        return {
            "status": "reference_missing",
            "reference_day": reference_day,
            "reference_count": 0,
            "observed_count": len(observed_codes),
            "overlap_count": 0,
            "coverage_ratio": 0.0,
        }
    overlap_count = len(observed_codes.intersection(reference_codes))
    coverage_ratio = overlap_count / len(reference_codes)
    return {
        "status": (
            "complete"
            if coverage_ratio >= THS_DAILY_MIN_REFERENCE_COVERAGE
            else "partial"
        ),
        "reference_day": reference_day,
        "reference_count": len(reference_codes),
        "observed_count": len(observed_codes),
        "overlap_count": overlap_count,
        "coverage_ratio": round(coverage_ratio, 6),
    }


def assess_ths_daily_frame(
    *,
    data_root: Path,
    trade_date: str,
    frame: pd.DataFrame,
) -> ThsDailyCompleteness:
    columns = getattr(frame, "columns", [])
    if "ts_code" not in columns:
        return {
            "status": "invalid",
            "reference_day": None,
            "reference_count": 0,
            "observed_count": 0,
            "overlap_count": 0,
            "coverage_ratio": 0.0,
        }
    series = frame["ts_code"]
    observed_codes = {
        str(value).strip()
        for value in series.tolist()
        if str(value).strip()
    }
    return assess_ths_daily_codes(
        data_root=data_root,
        trade_date=trade_date,
        observed_codes=observed_codes,
    )


def assess_ths_daily_file(
    *,
    data_root: Path,
    trade_date: str,
    path: Path,
) -> ThsDailyCompleteness:
    return assess_ths_daily_codes(
        data_root=data_root,
        trade_date=trade_date,
        observed_codes=_read_unique_codes(path),
    )


def is_ths_daily_complete(*, data_root: Path, trade_date: str, frame: pd.DataFrame) -> bool:
    return assess_ths_daily_frame(
        data_root=data_root,
        trade_date=trade_date,
        frame=frame,
    )["status"] == "complete"


def ths_daily_completeness_error(*, trade_date: str, result: ThsDailyCompleteness) -> str:
    return (
        "incomplete ths_daily reference coverage: "
        f"{trade_date}; status={result['status']}; "
        f"reference_day={result['reference_day'] or 'none'}; "
        f"coverage={result['coverage_ratio']:.4f}; "
        f"observed={result['observed_count']}; reference={result['reference_count']}"
    )


def validate_ths_daily_frame(*, data_root: Path, trade_date: str, frame: pd.DataFrame) -> str | None:
    result = assess_ths_daily_frame(data_root=data_root, trade_date=trade_date, frame=frame)
    return None if result["status"] == "complete" else ths_daily_completeness_error(
        trade_date=trade_date,
        result=result,
    )
