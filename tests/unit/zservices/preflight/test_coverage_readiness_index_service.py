# 文件路径：tests/unit/zservices/preflight/test_coverage_readiness_index_service.py
# 文件名：test_coverage_readiness_index_service.py
# 文件职责：回归保护 preflight/coverage_readiness canonical 入口的最小调度契约。

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest

import zservices.preflight.coverage_readiness.index_service as index_service


def test_ensure_coverage_readiness_dispatches_trading_calendar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_ready(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"status": "ready"}

    monkeypatch.setattr(index_service, "ensure_trading_calendar_ready", _fake_ready)

    out = index_service.ensure_coverage_readiness(
        kind="trading_calendar",
        start_date="2026-01-01",
        end_date="2026-01-02",
    )

    assert out == {"status": "ready"}
    assert calls == [{"start_date": "2026-01-01", "end_date": "2026-01-02"}]


def test_ensure_coverage_readiness_dispatches_local_stock_daily_coverage(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, Any]] = []

    def _fake_ready(**kwargs: Any) -> dict[str, Any]:
        calls.append(dict(kwargs))
        return {"missing_days": []}

    monkeypatch.setattr(index_service, "ensure_local_stock_daily_covers_trading_day_window", _fake_ready)

    out = index_service.ensure_coverage_readiness(
        kind="local_stock_daily_coverage",
        symbol="000001.SZ",
        end_date="2026-01-02",
    )

    assert out == {"missing_days": []}
    assert calls == [{"symbol": "000001.SZ", "end_date": "2026-01-02"}]


def test_ensure_coverage_readiness_rejects_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unsupported_coverage_readiness_kind"):
        index_service.ensure_coverage_readiness(kind="unknown")


def test_inspect_core_dataset_schema_handles_required_columns_and_date_alias() -> None:
    trading_calendar = pd.DataFrame({"cal_date": [20260102], "is_open": [1]})
    stock_daily = pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "date": ["2026-01-02"],
            "open": [1.0],
            "high": [2.0],
            "low": [0.5],
            "close": [1.5],
            "volume": [100.0],
        }
    )

    calendar_read = index_service.inspect_core_dataset_schema("trading_calendar", trading_calendar)
    stock_read = index_service.inspect_core_dataset_schema("stock_daily", stock_daily)

    assert calendar_read["status"] == "ready"
    assert calendar_read["primary_key"] == ["cal_date"]
    assert calendar_read["schema_fingerprint"]
    assert stock_read["status"] == "ready"
    assert stock_read["date_column"] == "date"
    assert stock_read["primary_key"] == ["symbol", "date"]
    assert stock_read["schema_fingerprint"]


def test_inspect_core_dataset_schema_reports_incompatible_columns() -> None:
    incomplete = pd.DataFrame({"symbol": ["000001.SZ"], "trade_date": ["2026-01-02"]})

    read = index_service.inspect_core_dataset_schema("stock_daily", incomplete)

    assert read["status"] == "incompatible"
    assert set(read["missing_columns"]) == {"open", "high", "low", "close", "volume"}
    assert read["schema_fingerprint"] is None


def test_generate_core_data_readiness_summary_preserves_no_write_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: dict[str, dict[str, object]] = {}

    def _calendar(**kwargs: object) -> list[str]:
        calls["calendar"] = dict(kwargs)
        return ["2026-01-02"]

    def _stock_daily(**kwargs: object) -> dict[str, object]:
        calls["stock_daily"] = dict(kwargs)
        return {"status": "ok", "checked": 1}

    def _raw_snapshot(**kwargs: object) -> dict[str, object]:
        calls["raw_snapshot"] = dict(kwargs)
        return {"status": "success", "summary": {"missing_required_total": 0}}

    monkeypatch.setattr(index_service, "ensure_trading_calendar_ready", _calendar)
    monkeypatch.setattr(index_service, "ensure_local_stock_daily_covers_trading_day_window", _stock_daily)
    monkeypatch.setattr(index_service, "generate_raw_snapshot_coverage_audit_report", _raw_snapshot)

    summary = index_service.generate_core_data_readiness_summary(
        calendar_args={"start_date": "2026-01-01", "end_date": "2026-01-02", "context": {}},
        stock_daily_args={"symbols": ["000001.SZ"], "write_report": True},
        raw_snapshot_args={"end_day": "20260102", "write": True},
        schema_frames={
            "trading_calendar": pd.DataFrame({"cal_date": [20260102], "is_open": [1]}),
            "stock_daily": pd.DataFrame(
                {
                    "symbol": ["000001.SZ"],
                    "trade_date": ["2026-01-02"],
                    "open": [1.0],
                    "high": [2.0],
                    "low": [0.5],
                    "close": [1.5],
                    "volume": [100.0],
                }
            ),
        },
    )

    assert summary["facts_only"] is True
    assert summary["no_write"] is True
    assert summary["scheduler_behavior_changed"] is False
    assert summary["checks"]["trading_calendar"]["status"] == "ready"
    assert summary["checks"]["local_stock_daily_coverage"]["status"] == "ready"
    assert summary["checks"]["raw_snapshot_coverage"]["status"] == "ready"
    assert calls["stock_daily"]["write_report"] is False
    assert calls["raw_snapshot"]["write"] is False
    assert summary["schema_reads"]["trading_calendar"]["status"] == "ready"
    assert summary["schema_reads"]["stock_daily"]["status"] == "ready"


def test_generate_core_data_readiness_summary_records_existing_failure_without_raising(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failure(**kwargs: object) -> object:
        raise RuntimeError("calendar unavailable")

    monkeypatch.setattr(index_service, "ensure_trading_calendar_ready", _failure)
    monkeypatch.setattr(
        index_service,
        "ensure_local_stock_daily_covers_trading_day_window",
        lambda **kwargs: {"status": "ok"},
    )
    monkeypatch.setattr(
        index_service,
        "generate_raw_snapshot_coverage_audit_report",
        lambda **kwargs: {"status": "success"},
    )

    summary = index_service.generate_core_data_readiness_summary(
        calendar_args={"start_date": "2026-01-01", "end_date": "2026-01-02", "context": {}},
        stock_daily_args={},
    )

    calendar = summary["checks"]["trading_calendar"]
    assert calendar["status"] == "unavailable"
    assert calendar["error_type"] == "RuntimeError"
    assert calendar["error"] == "calendar unavailable"
