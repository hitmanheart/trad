"""
文件路径：zservices/preflight/coverage_readiness/index_service.py
文件名：index_service.py
文件职责：
- 作为 preflight/coverage_readiness 子域的 canonical 入口；
- 统一收口 trading calendar readiness 与 local stock daily coverage 的 import surface；
- 不改变任何数据检查、失败语义或输出结构。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypedDict, cast

import pandas as pd

from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready
from zservices.preflight.local_data_coverage_service import (
    ensure_local_stock_daily_covers_trading_day_window,
)
from zservices.preflight.raw_snapshot_coverage_audit_service import (
    generate_raw_snapshot_coverage_audit_report,
)


@dataclass(frozen=True)
class CoreDatasetSchemaSpec:
    dataset_id: str
    required_columns: tuple[str, ...]
    date_columns: tuple[str, ...]
    primary_key_prefix: tuple[str, ...]


class CoreDatasetSchemaRead(TypedDict):
    dataset_id: str
    status: str
    required_columns: list[str]
    date_column: str | None
    primary_key: list[str]
    observed_columns: list[str]
    missing_columns: list[str]
    incompatible_reason: str | None
    schema_fingerprint: str | None


class CoreReadinessCheck(TypedDict, total=False):
    check_id: str
    status: str
    source_status: str | None
    result: object
    error_type: str
    error: str


class CoreDataReadinessSummary(TypedDict):
    facts_only: bool
    no_write: bool
    scheduler_behavior_changed: bool
    checks: dict[str, CoreReadinessCheck]
    schema_reads: dict[str, CoreDatasetSchemaRead]


_CORE_DATASET_SCHEMA_SPECS: dict[str, CoreDatasetSchemaSpec] = {
    "trading_calendar": CoreDatasetSchemaSpec(
        dataset_id="trading_calendar",
        required_columns=("cal_date", "is_open"),
        date_columns=("cal_date",),
        primary_key_prefix=(),
    ),
    "stock_daily": CoreDatasetSchemaSpec(
        dataset_id="stock_daily",
        required_columns=("symbol", "open", "high", "low", "close", "volume"),
        date_columns=("trade_date", "date"),
        primary_key_prefix=("symbol",),
    ),
}


def ensure_coverage_readiness(*, kind: str, **kwargs: object) -> object:
    normalized = str(kind or "").strip().lower()
    if normalized == "trading_calendar":
        return cast(Callable[..., object], ensure_trading_calendar_ready)(**kwargs)
    if normalized == "local_stock_daily_coverage":
        return cast(Callable[..., object], ensure_local_stock_daily_covers_trading_day_window)(**kwargs)
    raise ValueError(f"unsupported_coverage_readiness_kind:{kind}")


def inspect_core_dataset_schema(dataset_id: str, frame: pd.DataFrame) -> CoreDatasetSchemaRead:
    """只读检查核心落盘数据集的实际列与既有最小契约。"""
    normalized_id = str(dataset_id or "").strip()
    spec = _CORE_DATASET_SCHEMA_SPECS.get(normalized_id)
    if spec is None:
        raise ValueError(f"unsupported_core_dataset_schema:{dataset_id}")

    if not isinstance(frame, pd.DataFrame):
        return {
            "dataset_id": spec.dataset_id,
            "status": "incompatible",
            "required_columns": list(spec.required_columns),
            "date_column": None,
            "primary_key": list(spec.primary_key_prefix),
            "observed_columns": [],
            "missing_columns": list(spec.required_columns),
            "incompatible_reason": "received_not_dataframe",
            "schema_fingerprint": None,
        }

    observed_columns = sorted(str(column) for column in frame.columns)
    observed_set = set(observed_columns)
    missing_columns = [column for column in spec.required_columns if column not in observed_set]
    date_column = next((column for column in spec.date_columns if column in observed_set), None)
    if date_column is None:
        missing_columns.append("one_of:" + "/".join(spec.date_columns))

    primary_key = [*spec.primary_key_prefix]
    if date_column is not None:
        primary_key.append(date_column)
    if missing_columns:
        return {
            "dataset_id": spec.dataset_id,
            "status": "incompatible",
            "required_columns": list(spec.required_columns),
            "date_column": date_column,
            "primary_key": primary_key,
            "observed_columns": observed_columns,
            "missing_columns": missing_columns,
            "incompatible_reason": "required_columns_or_date_semantics_missing",
            "schema_fingerprint": None,
        }

    fingerprint_payload = {
        "dataset_id": spec.dataset_id,
        "observed_columns": observed_columns,
        "primary_key": primary_key,
        "required_columns": list(spec.required_columns),
    }
    fingerprint_text = json.dumps(fingerprint_payload, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    fingerprint = hashlib.sha256(fingerprint_text.encode("utf-8")).hexdigest()[:16]
    return {
        "dataset_id": spec.dataset_id,
        "status": "ready",
        "required_columns": list(spec.required_columns),
        "date_column": date_column,
        "primary_key": primary_key,
        "observed_columns": observed_columns,
        "missing_columns": [],
        "incompatible_reason": None,
        "schema_fingerprint": fingerprint,
    }


def _run_readiness_check(check_id: str, runner: Callable[[], object]) -> CoreReadinessCheck:
    try:
        result = runner()
    except Exception as error:
        return {
            "check_id": check_id,
            "status": "unavailable",
            "source_status": None,
            "error_type": type(error).__name__,
            "error": str(error),
        }

    source_status = result.get("status") if isinstance(result, dict) else None
    status = "ready" if source_status in {None, "success", "ok"} else "unavailable"
    return {
        "check_id": check_id,
        "status": status,
        "source_status": str(source_status) if source_status is not None else None,
        "result": result,
    }


def generate_core_data_readiness_summary(
    *,
    calendar_args: Mapping[str, object],
    stock_daily_args: Mapping[str, object],
    raw_snapshot_args: Mapping[str, object] | None = None,
    schema_frames: Mapping[str, pd.DataFrame] | None = None,
) -> CoreDataReadinessSummary:
    """汇总既有核心数据预检的只读结果，不改变任何底层失败语义。"""
    calendar_kwargs = dict(calendar_args)
    stock_daily_kwargs = dict(stock_daily_args)
    stock_daily_kwargs["write_report"] = False
    raw_snapshot_kwargs = dict(raw_snapshot_args or {})
    raw_snapshot_kwargs["write"] = False

    frames = schema_frames or {}
    schema_reads: dict[str, CoreDatasetSchemaRead] = {}
    for dataset_id in _CORE_DATASET_SCHEMA_SPECS:
        frame = frames.get(dataset_id)
        if frame is None:
            spec = _CORE_DATASET_SCHEMA_SPECS[dataset_id]
            schema_reads[dataset_id] = {
                "dataset_id": dataset_id,
                "status": "not_checked",
                "required_columns": list(spec.required_columns),
                "date_column": None,
                "primary_key": list(spec.primary_key_prefix),
                "observed_columns": [],
                "missing_columns": [],
                "incompatible_reason": None,
                "schema_fingerprint": None,
            }
        else:
            schema_reads[dataset_id] = inspect_core_dataset_schema(dataset_id, frame)

    return {
        "facts_only": True,
        "no_write": True,
        "scheduler_behavior_changed": False,
        "checks": {
            "trading_calendar": _run_readiness_check(
                "trading_calendar",
                lambda: cast(Callable[..., object], ensure_trading_calendar_ready)(**calendar_kwargs),
            ),
            "local_stock_daily_coverage": _run_readiness_check(
                "local_stock_daily_coverage",
                lambda: cast(Callable[..., object], ensure_local_stock_daily_covers_trading_day_window)(
                    **stock_daily_kwargs
                ),
            ),
            "raw_snapshot_coverage": _run_readiness_check(
                "raw_snapshot_coverage",
                lambda: cast(Callable[..., object], generate_raw_snapshot_coverage_audit_report)(
                    **raw_snapshot_kwargs
                ),
            ),
        },
        "schema_reads": schema_reads,
    }


__all__ = [
    "CoreDataReadinessSummary",
    "CoreDatasetSchemaRead",
    "ensure_coverage_readiness",
    "ensure_local_stock_daily_covers_trading_day_window",
    "ensure_trading_calendar_ready",
    "generate_core_data_readiness_summary",
    "inspect_core_dataset_schema",
]
