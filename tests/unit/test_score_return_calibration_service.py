"""
文件路径：tests/unit/test_score_return_calibration_service.py
文件名：test_score_return_calibration_service.py
文件职责：Score->Return 校准服务的轻量单测（不依赖真实行情 CSV）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

import pandas as pd
import pytest


def test_score_return_calibration_rejects_retired_global_history() -> None:
    from zservices.trading.score_return_calibration_service import (
        ScoreReturnCalibrationInputs,
        generate_score_return_calibration_report,
    )

    with pytest.raises(ValueError, match="legacy_global_offline_eval_history_retired"):
        generate_score_return_calibration_report(
            inputs=ScoreReturnCalibrationInputs(
                offline_eval_history_dir="runtime_data/trading_plan_offline_eval_history"
            ),
            write=False,
        )


class _FakeCalendar:
    def get_trading_dates(self, start_date: str, end_date: str):  # noqa: ANN001
        # Treat every day as a trading day to keep tests deterministic.
        days = pd.date_range(start=str(start_date), end=str(end_date), freq="D")
        return [d.strftime("%Y-%m-%d") for d in days]


class _FakeDM:
    def __init__(self, *, by_symbol: dict[str, tuple[float, float]]):
        # by_symbol[symbol] = (exit_close_multiplier_for_high_horizon, base_open)
        self._by_symbol = dict(by_symbol)

    def load_stock_data(self, symbol: str, start_date: str, end_date: str):  # noqa: ANN001
        sym = str(symbol)
        open0 = float(self._by_symbol.get(sym, (1.0, 100.0))[1])
        # Encode end_date-specific close via symbol mapping (simple enough for unit tests).
        mult = float(self._by_symbol.get(sym, (1.0, 100.0))[0])
        rows = [
            {"date": pd.to_datetime(str(start_date)), "open": open0, "close": open0},
            {"date": pd.to_datetime(str(end_date)), "open": open0, "close": open0 * mult},
        ]
        return pd.DataFrame(rows)


class _FakeDMIndex:
    """Return a DataFrame with DatetimeIndex (trade_date) and no explicit date column (matches SSOT manager)."""

    def __init__(self, *, by_symbol: dict[str, tuple[float, float]]):
        self._by_symbol = dict(by_symbol)

    def load_stock_data(self, symbol: str, start_date: str, end_date: str):  # noqa: ANN001
        sym = str(symbol)
        open0 = float(self._by_symbol.get(sym, (1.0, 100.0))[1])
        mult = float(self._by_symbol.get(sym, (1.0, 100.0))[0])
        idx = [pd.to_datetime(str(start_date)), pd.to_datetime(str(end_date))]
        df = pd.DataFrame(
            [
                {"symbol": sym, "open": open0, "close": open0},
                {"symbol": sym, "open": open0, "close": open0 * mult},
            ],
            index=idx,
        )
        df.index.name = "trade_date"
        return df


def _write_offline_eval_history_stub(
    hist_dir: Path,
    *,
    window_end: str,
    plan_root: str | None = None,
    evidence_mode: str = "real_weekly",
    artifact_identity: str | None = "formal_official_historical",
) -> None:
    hist_dir.mkdir(parents=True, exist_ok=True)
    p = hist_dir / f"{window_end}_demo_trading_plan_offline_eval.json"
    p.write_text(
        json.dumps(
            {
                "window_end": str(window_end),
                "inputs": {
                    "evidence_mode": str(evidence_mode),
                    **(
                        {"artifact_identity": str(artifact_identity)}
                        if artifact_identity is not None
                        else {}
                    ),
                    **({"plan_root": str(plan_root)} if plan_root else {}),
                },
                "results": {},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_default_plan(plan_root: Path, *, window_end: str) -> None:
    d = plan_root / str(window_end)
    d.mkdir(parents=True, exist_ok=True)
    (d / "trading_plan_default.json").write_text(
        json.dumps(
            {
                "signals": [
                    {"symbol": "AAA.SZ", "policy_entry_score": 0.90},
                    {"symbol": "BBB.SZ", "policy_entry_score": 0.10},
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _write_final_plan(plan_root: Path, *, window_end: str) -> None:
    d = plan_root / str(window_end)
    d.mkdir(parents=True, exist_ok=True)
    (d / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "signals": [
                    {"symbol": "AAA.SZ", "policy_entry_score": 0.90},
                    {"symbol": "BBB.SZ", "policy_entry_score": 0.10},
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def _official_plan_root(tmp_path: Path) -> Path:
    return tmp_path / "runtime_data" / "reset_archives" / "trading_reset_demo" / "reports__trader_plans"


def _dict_or_empty(value: object) -> dict[str, Any]:
    return cast(dict[str, Any], value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> list[Any]:
    return value if isinstance(value, list) else []


def _required_dict(value: object) -> dict[str, Any]:
    assert isinstance(value, dict)
    return cast(dict[str, Any], value)


def _required_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_score_return_calibration_success_minimal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import score_return_calibration_service as m

    # Redirect SSOT outputs into tmp_path (avoid polluting runtime_data).
    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    # Stub input dirs.
    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")

    # No cost to simplify assertions.
    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            max_windows=4,
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=True,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "success"
    assert bool(diag.get("ready_for_governed_enforce")) is True
    assert int(diag.get("n_samples_total") or 0) == 2

    # Check bucketed means: AAA in [0.8,1.0], BBB in [0.0,0.2)
    r = _dict_or_empty(rep.get("results"))
    d = _dict_or_empty(r.get("default"))
    h5 = _dict_or_empty(d.get("5"))
    buckets = _list_or_empty(h5.get("buckets"))
    by_id = {str(b.get("bucket_id")): b for b in buckets if isinstance(b, dict)}

    b_hi = _required_dict(by_id.get("[0.80,1.00]"))
    b_lo = _required_dict(by_id.get("[0.00,0.20)"))
    assert int(b_hi.get("n_samples") or 0) == 1
    assert int(b_lo.get("n_samples") or 0) == 1
    assert abs(_required_float(b_hi.get("expected_net_return_mean")) - 0.10) < 1e-9
    assert abs(_required_float(b_lo.get("expected_net_return_mean")) - (-0.10)) < 1e-9

    # SSOT writes: last + history.
    assert (tmp_path / "score_return_calibration_last.json").exists()
    assert (tmp_path / "score_return_calibration_history").exists()


def test_score_return_calibration_as_of_date_excludes_future_windows(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """防偷看未来：当 as_of_date 提前时，不得把更晚的 window_end 证据混进校准。"""
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")
    _write_offline_eval_history_stub(hist_dir, window_end="2026-03-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-03-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            as_of_date="2026-02-15",
            max_windows=10,
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "success"
    assert int(diag.get("n_samples_total") or 0) == 2

    assert str(rep.get("window_end")) == "2026-02-01"
    inp = _dict_or_empty(rep.get("inputs"))
    assert str(inp.get("as_of_date")) == "2026-02-15"
    used = _list_or_empty(inp.get("window_ends_used"))
    assert "2026-03-01" not in [str(x) for x in used]


def test_score_return_calibration_supports_datetime_index_df(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression: unified data manager often returns DatetimeIndex(trade_date) without a date column."""
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDMIndex(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "success"
    assert int(diag.get("n_samples_total") or 0) == 2


def test_score_return_calibration_uses_governed_history_plan_root_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """RL 减负/Bayes 证据：history 绑定 reset_archive 计划根时，只读该正式根。"""
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    fallback_root = tmp_path / "reports" / "trader_plans"
    reset_root = tmp_path / "runtime_data" / "reset_archives" / "trading_reset_demo" / "reports__trader_plans"
    _write_offline_eval_history_stub(
        hist_dir,
        window_end="2026-02-01",
        plan_root=str(reset_root),
        evidence_mode="replay_weekly",
        artifact_identity="formal_reset_archive_historical",
    )
    # Fallback exists but is empty; governed history root has the actual formal plan.
    (fallback_root / "2026-02-01").mkdir(parents=True, exist_ok=True)
    (fallback_root / "2026-02-01" / "trading_plan_final.json").write_text(
        json.dumps({"signals": []}),
        encoding="utf-8",
    )
    _write_final_plan(reset_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(fallback_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    inp = _dict_or_empty(rep.get("inputs"))
    roots = _dict_or_empty(inp.get("plan_root_by_window_end"))
    counts = _dict_or_empty(diag.get("plan_root_resolution_counts"))

    assert str(diag.get("status")) == "success"
    assert int(diag.get("n_samples_total") or 0) == 2
    assert str(roots.get("2026-02-01")).endswith("runtime_data/reset_archives/trading_reset_demo/reports__trader_plans")
    assert int(counts.get("history_governed_safe") or 0) == 1
    assert "input_fallback" not in counts


def test_score_return_calibration_accepts_final_only_for_formal_identity(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(
        hist_dir,
        window_end="2026-02-01",
        plan_root=str(plan_root),
        evidence_mode="replay_weekly",
    )
    _write_final_plan(plan_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "success"
    assert int(diag.get("n_samples_total") or 0) == 2


@pytest.mark.parametrize("artifact_identity", ["research_sandbox", None])
def test_score_return_calibration_rejects_non_formal_history_for_governed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    artifact_identity: str | None,
) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    fallback_root = tmp_path / "reports" / "trader_plans"
    research_root = tmp_path / "runtime_data" / "held_action_replay_sandboxes" / "demo" / "generated_plans"
    _write_offline_eval_history_stub(
        hist_dir,
        window_end="2026-02-01",
        plan_root=str(research_root),
        evidence_mode="replay_weekly",
        artifact_identity=artifact_identity,
    )
    _write_default_plan(research_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(fallback_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=1,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    counts = _dict_or_empty(diag.get("plan_root_resolution_counts"))

    assert str(diag.get("status")) == "insufficient_calibration_data"
    assert int(diag.get("n_samples_total") or 0) == 0
    assert int(counts.get("missing") or 0) == 1


def test_score_return_calibration_fail_closed_when_insufficient(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=10,  # force insufficient
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "insufficient_calibration_data"
    assert bool(diag.get("ready_for_governed_enforce")) is False


def test_score_return_calibration_paper_threshold_does_not_relax_governed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            retention_days=365,
            min_total_samples=10,
            paper_min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    stale_policy = _dict_or_empty(rep.get("stale_policy"))
    assert str(diag.get("status")) == "insufficient_calibration_data"
    assert bool(diag.get("ready_for_governed_enforce")) is False
    assert diag.get("ready_horizons") == []
    assert bool(diag.get("ready_for_paper_enforce")) is True
    assert diag.get("paper_ready_horizons") == [5]
    assert int(stale_policy.get("min_total_samples") or 0) == 10
    assert int(stale_policy.get("paper_min_total_samples") or 0) == 2


def test_score_return_calibration_ready_uses_mature_horizon_not_global_total(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    _write_final_plan(plan_root, window_end="2026-02-01")

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    class _ShortCalendar:
        def get_trading_dates(self, start_date: str, end_date: str):  # noqa: ANN001
            days = pd.date_range(start=str(start_date), periods=30, freq="D")
            return [d.strftime("%Y-%m-%d") for d in days if d.strftime("%Y-%m-%d") <= str(end_date)]

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5, 60],
            retention_days=365,
            min_total_samples=2,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_ShortCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (0.90, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    assert str(diag.get("status")) == "success"
    assert bool(diag.get("ready_for_governed_enforce")) is True
    assert diag.get("samples_by_horizon") == {"5": 2, "60": 0}
    assert diag.get("ready_horizons") == [5]


def test_score_return_calibration_excludes_policy_hold_carry_forward_without_score(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import score_return_calibration_service as m

    monkeypatch.setattr(m, "OUT_LAST", tmp_path / "score_return_calibration_last.json")
    monkeypatch.setattr(m, "OUT_HIST_DIR", tmp_path / "score_return_calibration_history")

    hist_dir = tmp_path / "offline_eval_history"
    plan_root = _official_plan_root(tmp_path)
    _write_offline_eval_history_stub(hist_dir, window_end="2026-02-01", plan_root=str(plan_root))
    d = plan_root / "2026-02-01"
    d.mkdir(parents=True, exist_ok=True)
    (d / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "signals": [
                    {"symbol": "AAA.SZ", "policy_entry_score": 0.90},
                    {
                        "symbol": "BBB.SZ",
                        "source_traders": ["policy_hold_carry_forward"],
                        "policy_original_target_position": 0.0,
                        "target_position": 0.1,
                        "policy_applied": True,
                    },
                ]
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    import config.unified_config_v2 as uc

    class _BT:
        commission = 0.0
        slippage = 0.0

    monkeypatch.setattr(uc, "get_backtest_config", lambda: _BT())

    rep = m.generate_score_return_calibration_report(
        inputs=m.ScoreReturnCalibrationInputs(
            offline_eval_history_dir=str(hist_dir),
            plan_root=str(plan_root),
            trader_types=["default"],
            horizons_days=[5],
            max_windows=4,
            retention_days=365,
            min_total_samples=1,
            min_samples_per_bucket=1,
            max_age_days=9999,
        ),
        write=False,
        calendar=_FakeCalendar(),
        data_manager=_FakeDM(by_symbol={"AAA.SZ": (1.10, 100.0), "BBB.SZ": (1.00, 100.0)}),
    )

    diag = _dict_or_empty(rep.get("diagnostics"))
    skipped = _dict_or_empty(diag.get("skipped"))
    assert int(diag.get("n_samples_total") or 0) == 1
    assert int(skipped.get("policy_carry_forward_without_score") or 0) == 1
    assert int(skipped.get("missing_score") or 0) == 0
