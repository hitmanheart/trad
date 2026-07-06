"""
文件路径：tests/tools/test_weekly_offline_eval_refresh_derived.py
文件名：test_weekly_offline_eval_refresh_derived.py
文件职责：
- 保护 replay/backfill 的 --refresh-derived 会同步刷新 posterior 相关正式 latest；
- 避免未来再次出现"history 已补齐，但 posterior latest 还是旧值"的假阻断。
"""

from __future__ import annotations

import sys

import zservices.preflight.readout.index_service as weekly_readout_service
import zservices.trading.market_env_trader_weight_calibration_service as market_env_service
import zservices.trading.position_sizing_posterior_service as posterior_service
import zservices.trading.promotion_evidence_service as promotion_service
import zservices.trading.score_return_calibration_service as score_calibration_service
import zservices.trading.trading_plan_offline_evaluation_service as offline_eval_service
from tools import backfill_weekly_offline_eval_history as backfill_tool, replay_weekly_offline_eval_history as replay_tool


def _record_call(calls: list[str], name: str) -> dict[str, object]:
    calls.append(name)
    return {}


def _install_fake_refresh_modules(monkeypatch, calls: list[str]) -> None:
    def _weekly_progress(*, write: bool) -> dict[str, object]:
        return _record_call(calls, "weekly_progress")

    def _market_env(*, write: bool) -> dict[str, object]:
        return _record_call(calls, "market_env")

    def _score_return_calibration(*, write: bool) -> dict[str, object]:
        return _record_call(calls, "score_return_calibration")

    class _Inputs:
        def __init__(self, **kwargs: object) -> None:
            self.kwargs = dict(kwargs)

    def _posterior(*, inputs: _Inputs, write: bool) -> dict[str, object]:
        calls.append(f"position_sizing_posterior:{inputs.kwargs.get('horizons_days')}")
        return {}

    def _promotion_evidence(*, write: bool) -> dict[str, object]:
        return _record_call(calls, "promotion_evidence")

    monkeypatch.setattr(weekly_readout_service, "generate_weekly_evidence_progress_report", _weekly_progress)
    monkeypatch.setattr(
        market_env_service,
        "generate_market_env_trader_weight_policy_report",
        _market_env,
    )
    monkeypatch.setattr(
        score_calibration_service,
        "generate_score_return_calibration_report",
        _score_return_calibration,
    )
    monkeypatch.setattr(posterior_service, "PositionSizingPosteriorInputs", _Inputs)
    monkeypatch.setattr(posterior_service, "generate_position_sizing_posterior_report", _posterior)
    monkeypatch.setattr(promotion_service, "generate_promotion_evidence_report", _promotion_evidence)


def test_replay_refresh_derived_includes_posterior_chain(monkeypatch) -> None:
    calls: list[str] = []
    _install_fake_refresh_modules(monkeypatch, calls)

    replay_tool._refresh_derived_reports()

    assert calls == [
        "weekly_progress",
        "market_env",
        "score_return_calibration",
        "position_sizing_posterior:[5, 20, 60]",
        "promotion_evidence",
    ]


def test_backfill_refresh_derived_includes_posterior_chain(monkeypatch) -> None:
    calls: list[str] = []
    _install_fake_refresh_modules(monkeypatch, calls)

    backfill_tool._refresh_derived_reports()

    assert calls == [
        "weekly_progress",
        "market_env",
        "score_return_calibration",
        "position_sizing_posterior:[5, 20, 60]",
        "promotion_evidence",
    ]


def test_replay_weekly_offline_eval_uses_formal_current_evidence_mode_by_default(monkeypatch) -> None:
    from pathlib import Path

    calls: list[dict[str, object]] = []

    monkeypatch.setattr(replay_tool, "_list_plan_days", lambda **kwargs: [replay_tool.date(2026, 3, 6)])
    monkeypatch.setattr(replay_tool, "_pick_weekly_window_ends", lambda days: list(days))
    monkeypatch.setattr(replay_tool, "_iter_iso_weeks_with_trading_days", lambda sd, ed: [(2026, 10)])

    def _fake_generate(**kwargs: object) -> dict[str, object]:
        calls.append(dict(kwargs))
        return {"summary": "ok"}

    monkeypatch.setattr(
        offline_eval_service,
        "generate_trading_plan_offline_evaluation_report",
        _fake_generate,
    )

    monkeypatch.setattr(
        sys,
        "argv",
        [
            "replay_weekly_offline_eval_history.py",
            "--plan-root",
            str(Path("reports") / "trader_plans"),
            "--start-day",
            "2026-03-01",
            "--end-day",
            "2026-03-08",
        ],
    )

    rc = replay_tool.main()

    assert rc == 0
    assert len(calls) == 1
    assert calls[0]["evidence_mode"] == "replay_weekly"
