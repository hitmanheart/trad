"""
文件路径：tests/unit/zservices/preflight/test_distribution_t_track_long_window_eval_service.py
文件名：test_distribution_t_track_long_window_eval_service.py
文件职责：验证 `T轨` research-only 长窗评估摘要的最小窗口汇总、5日后验代理收益与边界约束。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from zservices.preflight.distribution_t_track_long_window_eval_service import (
    PRODUCER_VERSION,
    SCHEMA_VERSION,
    generate_distribution_t_track_long_window_eval,
)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return value


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(row) for row in value]


def _require_float(value: object) -> float:
    assert isinstance(value, (int, float))
    return float(value)


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_stock_daily_csv(root: Path, trade_date: str, rows: list[str]) -> None:
    path = root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily" / f"{trade_date.replace('-', '')}_stock_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n" + "\n".join(rows) + "\n",
        encoding="utf-8",
    )


def _write_plan(path: Path, symbol: str, target_position: float) -> None:
    _write_json(
        path,
        {
            "plan_metadata": {"generated_at": "2026-05-28T09:00:00+08:00"},
            "signals": [{"symbol": symbol, "target_position": target_position, "owner_trader": "stable"}],
            "trading_plan": {"orders": [], "status": "ok"},
        },
    )


def test_generate_distribution_t_track_long_window_eval_summarizes_proxy_gain(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path

    baseline_a = tmp_path / "reports" / "trader_plans" / "2026-05-28" / "trading_plan_baseline.json"
    final_a = tmp_path / "reports" / "trader_plans" / "2026-05-28" / "trading_plan_final.json"
    baseline_b = tmp_path / "reports" / "trader_plans" / "2026-05-29" / "trading_plan_baseline.json"
    final_b = tmp_path / "reports" / "trader_plans" / "2026-05-29" / "trading_plan_final.json"
    _write_plan(baseline_a, "AAA.SZ", 0.3)
    _write_plan(final_a, "AAA.SZ", 0.0)
    _write_plan(baseline_b, "BBB.SZ", 0.5)
    _write_plan(final_b, "BBB.SZ", 0.25)

    _write_json(
        runtime_root / "distribution_plan_adjustment_history" / "2026-05-28__demo.json",
        {
            "as_of_date": "2026-05-28",
            "status": "ready",
            "plan_paths": {
                "baseline_plan_path": "reports/trader_plans/2026-05-28/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-28/trading_plan_final.json",
            },
            "distribution_plan_adjustment": {"adjusted_symbols": ["AAA.SZ"]},
        },
    )
    _write_json(
        runtime_root / "distribution_plan_adjustment_history" / "2026-05-29__demo.json",
        {
            "as_of_date": "2026-05-29",
            "status": "ready",
            "plan_paths": {
                "baseline_plan_path": "reports/trader_plans/2026-05-29/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-29/trading_plan_final.json",
            },
            "distribution_plan_adjustment": {"adjusted_symbols": ["BBB.SZ"]},
        },
    )

    rows_by_day = {
        "2026-05-28": ["2026-05-28,AAA.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-05-29": ["2026-05-29,AAA.SZ,10,10.1,9.9,10,0,1,1", "2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,AAA.SZ,9.0,9.1,8.9,9.0,0,1,1", "2026-06-01,BBB.SZ,9.6,9.7,9.5,9.6,0,1,1"],
        "2026-06-02": ["2026-06-02,AAA.SZ,8.8,8.9,8.7,8.8,0,1,1", "2026-06-02,BBB.SZ,9.4,9.5,9.3,9.4,0,1,1"],
        "2026-06-03": ["2026-06-03,AAA.SZ,8.7,8.8,8.6,8.7,0,1,1", "2026-06-03,BBB.SZ,9.3,9.4,9.2,9.3,0,1,1"],
        "2026-06-04": ["2026-06-04,AAA.SZ,8.6,8.7,8.5,8.6,0,1,1", "2026-06-04,BBB.SZ,9.2,9.3,9.1,9.2,0,1,1"],
        "2026-06-05": ["2026-06-05,AAA.SZ,8.5,8.6,8.4,8.5,0,1,1", "2026-06-05,BBB.SZ,9.1,9.2,9.0,9.1,0,1,1"],
        "2026-06-08": ["2026-06-08,AAA.SZ,8.4,8.5,8.3,8.4,0,1,1", "2026-06-08,BBB.SZ,9.0,9.1,8.9,9.0,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_t_track_long_window_eval(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        repo_root=repo_root,
        as_of_date="2026-05-29",
        write=True,
    )

    assert out["schema_version"] == SCHEMA_VERSION
    assert out["producer_version"] == PRODUCER_VERSION
    assert out["status"] == "ready"
    summary = _require_mapping(out["summary"])
    assert summary["replayed_window_count"] == 2
    assert summary["evaluated_window_count"] == 2
    assert summary["actionable_window_count"] == 2
    assert _require_float(summary["improved_window_count"]) >= 1
    assert _require_float(summary["delta_plan_return_5d_proxy_mean"]) > 0.0
    assert _require_float(summary["negative_return_improved_rate"]) > 0.0
    by_horizon = _require_mapping(summary["by_horizon"])
    assert "10d" in by_horizon
    by_trader_style = _require_mapping(summary["by_trader_style"])
    stable_view = _require_mapping(by_trader_style["stable"])
    assert stable_view["primary_horizon_days"] == 20
    assert stable_view["adjusted_symbol_count"] == 2
    stable_by_horizon = _require_mapping(stable_view["by_horizon"])
    assert "20d" in stable_by_horizon
    window_row = _require_mapping_rows(out["window_rows"])[0]
    symbol_row = _require_mapping_rows(window_row["symbol_rows"])[0]
    assert symbol_row["symbol"] == "AAA.SZ"
    assert symbol_row["owner_trader"] == "stable"
    horizon_return_rows = _require_mapping(window_row["horizon_return_rows"])
    five_day_row = _require_mapping(horizon_return_rows["5d"])
    assert five_day_row["evaluated_symbol_count"] == 1
    assert (runtime_root / "research" / "distribution_t_track" / "distribution_t_track_long_window_eval_last.json").exists()
    assert any((runtime_root / "research" / "distribution_t_track" / "distribution_t_track_long_window_eval_history").glob("*.json"))


def test_generate_distribution_t_track_long_window_eval_handles_missing_history(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"

    out = generate_distribution_t_track_long_window_eval(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        repo_root=tmp_path,
        as_of_date="2026-05-29",
        write=False,
    )

    assert out["status"] == "insufficient_history"
    summary = _require_mapping(out["summary"])
    assert summary["replayed_window_count"] == 0
    assert summary["evaluated_window_count"] == 0


def test_generate_distribution_t_track_long_window_eval_uses_latest_adjustment_per_day(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path

    baseline = tmp_path / "reports" / "trader_plans" / "2026-05-29" / "trading_plan_baseline.json"
    final = tmp_path / "reports" / "trader_plans" / "2026-05-29" / "trading_plan_final.json"
    _write_plan(baseline, "BBB.SZ", 0.5)
    _write_plan(final, "BBB.SZ", 0.25)

    _write_json(
        runtime_root / "distribution_plan_adjustment_history" / "2026-05-29__20260530T010000Z.json",
        {
            "as_of_date": "2026-05-29",
            "status": "baseline_only",
            "plan_paths": {
                "baseline_plan_path": "reports/trader_plans/2026-05-29/trading_plan_baseline.json",
                "final_plan_path": "",
            },
            "distribution_plan_adjustment": {"adjusted_symbols": []},
        },
    )
    _write_json(
        runtime_root / "distribution_plan_adjustment_history" / "2026-05-29__20260530T020000Z.json",
        {
            "as_of_date": "2026-05-29",
            "status": "ready",
            "plan_paths": {
                "baseline_plan_path": "reports/trader_plans/2026-05-29/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-29/trading_plan_final.json",
            },
            "distribution_plan_adjustment": {"adjusted_symbols": ["BBB.SZ"]},
        },
    )

    rows_by_day = {
        "2026-05-29": ["2026-05-29,BBB.SZ,10,10.1,9.9,10,0,1,1"],
        "2026-06-01": ["2026-06-01,BBB.SZ,9.6,9.7,9.5,9.6,0,1,1"],
        "2026-06-02": ["2026-06-02,BBB.SZ,9.4,9.5,9.3,9.4,0,1,1"],
        "2026-06-03": ["2026-06-03,BBB.SZ,9.3,9.4,9.2,9.3,0,1,1"],
        "2026-06-04": ["2026-06-04,BBB.SZ,9.2,9.3,9.1,9.2,0,1,1"],
        "2026-06-05": ["2026-06-05,BBB.SZ,9.1,9.2,9.0,9.1,0,1,1"],
        "2026-06-08": ["2026-06-08,BBB.SZ,9.0,9.1,8.9,9.0,0,1,1"],
    }
    for trade_date, rows in rows_by_day.items():
        _write_stock_daily_csv(tmp_path, trade_date, rows)

    out = generate_distribution_t_track_long_window_eval(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        repo_root=repo_root,
        as_of_date="2026-05-29",
        write=False,
    )

    summary = _require_mapping(out["summary"])
    assert summary["replayed_window_count"] == 1
    assert summary["actionable_window_count"] == 1
    assert summary["evaluated_window_count"] == 1


def test_generate_distribution_t_track_long_window_eval_records_missing_future_return_dates(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    repo_root = tmp_path

    baseline = tmp_path / "reports" / "trader_plans" / "2026-05-22" / "trading_plan_baseline.json"
    final = tmp_path / "reports" / "trader_plans" / "2026-05-22" / "trading_plan_final.json"
    _write_plan(baseline, "BBB.SZ", 0.5)
    _write_plan(final, "BBB.SZ", 0.25)
    _write_json(
        runtime_root / "distribution_plan_adjustment_history" / "2026-05-22__20260530T020000Z.json",
        {
            "as_of_date": "2026-05-22",
            "status": "ready",
            "plan_paths": {
                "baseline_plan_path": "reports/trader_plans/2026-05-22/trading_plan_baseline.json",
                "final_plan_path": "reports/trader_plans/2026-05-22/trading_plan_final.json",
            },
            "distribution_plan_adjustment": {"adjusted_symbols": ["BBB.SZ"]},
        },
    )
    for trade_date in ("2026-05-22", "2026-05-26", "2026-05-27", "2026-05-28"):
        _write_stock_daily_csv(tmp_path, trade_date, [f"{trade_date},BBB.SZ,10,10.1,9.9,10,0,1,1"])

    out = generate_distribution_t_track_long_window_eval(
        runtime_root=runtime_root,
        output_root=runtime_root / "research" / "distribution_t_track",
        repo_root=repo_root,
        as_of_date="2026-05-22",
        write=False,
    )

    summary = _require_mapping(out["summary"])
    assert summary["replayed_window_count"] == 1
    assert summary["actionable_window_count"] == 0
    assert summary["missing_future_return_window_count"] == 1
    assert summary["missing_future_return_dates"] == ["2026-05-22"]
    assert summary["available_trade_day_end"] == "20260528"
