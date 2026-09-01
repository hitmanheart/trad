"""
文件路径：tests/tools/test_backfill_market_breadth_daily_history.py
文件名：test_backfill_market_breadth_daily_history.py
文件职责：验证市场广度 facts-only 历史回填脚本按交易日复用单日生成服务，不改变训练或交易行为。
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import Any

import pytest


def _write_calendar(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(
            [
                "trade_date,is_open",
                "20260401,1",
                "20260402,0",
                "20260403,1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def test_backfill_market_breadth_daily_history_reuses_daily_generator(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.backfill_market_breadth_daily_history")
    calendar = tmp_path / "trading_calendar.csv"
    output_root = tmp_path / "runtime_data"
    _write_calendar(calendar)
    calls: list[str] = []
    publish_last_calls: list[bool] = []

    def _fake_generate_market_breadth_daily_report(**kwargs: Any) -> dict[str, Any]:
        as_of_date = str(kwargs["as_of_date"])
        calls.append(as_of_date)
        publish_last_calls.append(bool(kwargs["publish_last"]))
        return {
            "status": "ready",
            "reason": "",
            "source_trade_date": as_of_date,
            "no_behavior_change": True,
            "artifacts": {
                "history_path": f"runtime_data/market_breadth_daily_history/{as_of_date}_demo_market_breadth_daily.json"
            },
        }

    monkeypatch.setattr(module, "generate_market_breadth_daily_report", _fake_generate_market_breadth_daily_report)

    payload = module.backfill_market_breadth_daily_history(
        start_day="20260401",
        end_day="20260403",
        trading_calendar=calendar,
        output_root=output_root,
        write=True,
    )

    assert payload["facts_only"] is True
    assert payload["no_training_or_trading_behavior_change"] is True
    assert payload["summary"]["open_days"] == 2
    assert payload["summary"]["ready"] == 2
    assert calls == ["2026-04-01", "2026-04-03"]
    assert publish_last_calls == [False, True]


def test_backfill_market_breadth_daily_history_skips_existing_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.backfill_market_breadth_daily_history")
    calendar = tmp_path / "trading_calendar.csv"
    output_root = tmp_path / "runtime_data"
    _write_calendar(calendar)
    hist_dir = output_root / "market_breadth_daily_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    (hist_dir / "2026-04-01_demo_market_breadth_daily.json").write_text("{}", encoding="utf-8")
    calls: list[str] = []

    def _fake_generate_market_breadth_daily_report(**kwargs: Any) -> dict[str, Any]:
        calls.append(str(kwargs["as_of_date"]))
        return {"status": "ready", "reason": "", "source_trade_date": kwargs["as_of_date"], "no_behavior_change": True, "artifacts": {}}

    monkeypatch.setattr(module, "generate_market_breadth_daily_report", _fake_generate_market_breadth_daily_report)

    payload = module.backfill_market_breadth_daily_history(
        start_day="20260401",
        end_day="20260403",
        trading_calendar=calendar,
        output_root=output_root,
        write=True,
    )

    assert payload["summary"]["skipped_existing"] == 1
    assert payload["summary"]["ready"] == 1
    assert calls == ["2026-04-03"]


def test_backfill_market_breadth_daily_history_does_not_regress_latest_pointer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.backfill_market_breadth_daily_history")
    calendar = tmp_path / "trading_calendar.csv"
    output_root = tmp_path / "runtime_data"
    _write_calendar(calendar)
    output_root.mkdir(parents=True, exist_ok=True)
    (output_root / "market_breadth_daily_last.json").write_text(
        '{"as_of_date":"2026-04-10","source_trade_date":"2026-04-10"}\n',
        encoding="utf-8",
    )
    publish_last_calls: list[bool] = []

    def _fake_generate_market_breadth_daily_report(**kwargs: Any) -> dict[str, Any]:
        publish_last_calls.append(bool(kwargs["publish_last"]))
        return {
            "status": "ready",
            "reason": "",
            "source_trade_date": kwargs["as_of_date"],
            "no_behavior_change": True,
            "artifacts": {},
        }

    monkeypatch.setattr(module, "generate_market_breadth_daily_report", _fake_generate_market_breadth_daily_report)
    payload = module.backfill_market_breadth_daily_history(
        start_day="20260401",
        end_day="20260403",
        trading_calendar=calendar,
        output_root=output_root,
        write=True,
    )

    assert payload["summary"]["ready"] == 2
    assert publish_last_calls == [False, False]


def test_backfill_market_breadth_daily_history_ignores_non_object_artifacts(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("tools.diagnostics.backfill_market_breadth_daily_history")
    calendar = tmp_path / "trading_calendar.csv"
    _write_calendar(calendar)

    def _fake_generate_market_breadth_daily_report(**kwargs: Any) -> dict[str, Any]:
        return {
            "status": "ready",
            "reason": "",
            "source_trade_date": kwargs["as_of_date"],
            "no_behavior_change": True,
            "artifacts": ["not-a-json-object"],
        }

    monkeypatch.setattr(module, "generate_market_breadth_daily_report", _fake_generate_market_breadth_daily_report)
    payload = module.backfill_market_breadth_daily_history(
        start_day="20260401",
        end_day="20260401",
        trading_calendar=calendar,
        output_root=tmp_path / "runtime_data",
        write=True,
    )

    results_sample = payload["results_sample"]
    assert isinstance(results_sample, list)
    assert results_sample[0]["history_path"] is None
