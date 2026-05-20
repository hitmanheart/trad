"""
文件路径：tests/tools/test_weekly_offline_eval_refresh_derived.py
文件名：test_weekly_offline_eval_refresh_derived.py
文件职责：
- 保护 replay/backfill 的 --refresh-derived 会同步刷新 posterior 相关正式 latest；
- 避免未来再次出现“history 已补齐，但 posterior latest 还是旧值”的假阻断。
"""

from __future__ import annotations

import sys
import types

from tools import backfill_weekly_offline_eval_history as backfill_tool
from tools import replay_weekly_offline_eval_history as replay_tool


def _install_fake_refresh_modules(monkeypatch, calls: list[str]) -> None:
    weekly_mod = types.ModuleType("zservices.preflight.weekly_evidence_progress_service")
    weekly_mod.generate_weekly_evidence_progress_report = lambda *, write: calls.append("weekly_progress") or {}

    market_mod = types.ModuleType("zservices.trading.market_env_trader_weight_calibration_service")
    market_mod.generate_market_env_trader_weight_policy_report = lambda *, write: calls.append("market_env") or {}

    calibration_mod = types.ModuleType("zservices.trading.score_return_calibration_service")
    calibration_mod.generate_score_return_calibration_report = lambda *, write: calls.append("score_return_calibration") or {}

    posterior_mod = types.ModuleType("zservices.trading.position_sizing_posterior_service")

    class _Inputs:
        def __init__(self, **kwargs):
            self.kwargs = dict(kwargs)

    def _posterior(*, inputs, write):
        calls.append(f"position_sizing_posterior:{inputs.kwargs.get('horizons_days')}")
        return {}

    posterior_mod.PositionSizingPosteriorInputs = _Inputs
    posterior_mod.generate_position_sizing_posterior_report = _posterior

    promotion_mod = types.ModuleType("zservices.trading.promotion_evidence_service")
    promotion_mod.generate_promotion_evidence_report = lambda *, write: calls.append("promotion_evidence") or {}

    monkeypatch.setitem(sys.modules, weekly_mod.__name__, weekly_mod)
    monkeypatch.setitem(sys.modules, market_mod.__name__, market_mod)
    monkeypatch.setitem(sys.modules, calibration_mod.__name__, calibration_mod)
    monkeypatch.setitem(sys.modules, posterior_mod.__name__, posterior_mod)
    monkeypatch.setitem(sys.modules, promotion_mod.__name__, promotion_mod)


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
    import sys
    from pathlib import Path

    calls: list[dict[str, object]] = []

    monkeypatch.setattr(replay_tool, "_list_plan_days", lambda **kwargs: [replay_tool.date(2026, 3, 6)])
    monkeypatch.setattr(replay_tool, "_pick_weekly_window_ends", lambda days: list(days))
    monkeypatch.setattr(replay_tool, "_iter_iso_weeks_with_trading_days", lambda sd, ed: [(2026, 10)])

    def _fake_generate(**kwargs):
        calls.append(dict(kwargs))
        return {"summary": "ok"}

    fake_mod = types.ModuleType("zservices.trading.trading_plan_offline_evaluation_service")
    fake_mod.generate_trading_plan_offline_evaluation_report = _fake_generate
    monkeypatch.setitem(sys.modules, fake_mod.__name__, fake_mod)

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
