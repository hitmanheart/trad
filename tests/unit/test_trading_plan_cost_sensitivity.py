"""
文件路径：tests/unit/test_trading_plan_cost_sensitivity.py
文件名：test_trading_plan_cost_sensitivity.py
文件职责：验证成本敏感性诊断的日线参与率口径与 offline_eval no-write 边界。
"""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Mapping
from pathlib import Path
from types import SimpleNamespace

import pytest


def _load_module() -> object:
    path = Path("tools/diagnostics/trading_plan_cost_sensitivity.py")
    spec = importlib.util.spec_from_file_location("trading_plan_cost_sensitivity", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("diagnostic module spec missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cost_sensitivity_uses_lot_adjusted_participation_and_no_write_evaluator(tmp_path: Path) -> None:
    module = _load_module()
    plan_root = tmp_path / "reports" / "trader_plans"
    plan_dir = plan_root / "2026-01-02"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_final.json").write_text(
        json.dumps(
            {
                "trading_plan": {
                    "orders": [
                        {"symbol": "000001.SZ", "action": "buy", "quantity": 1000, "price": 10, "value": 10000}
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    later_plan_dir = plan_root / "2026-01-05"
    later_plan_dir.mkdir()
    (later_plan_dir / "trading_plan_final.json").write_bytes(
        (plan_dir / "trading_plan_final.json").read_bytes()
    )
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("cal_date,is_open\n20260102,1\n20260105,1\n20260106,1\n", encoding="utf-8")
    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    (daily_root / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n"
        "2026-01-05,000001.SZ,10,10.5,9.5,10.2,2,100,1000\n",
        encoding="utf-8",
    )
    calls: list[Mapping[str, object]] = []

    def fake_evaluator(**kwargs: object) -> Mapping[str, object]:
        calls.append(kwargs)
        return {
            "window_end": "2026-01-02",
            "results": {
                "default__1": {
                    "trader_type": "default",
                    "horizon": 1,
                    "candidate": {
                        "raw_metrics_before_effective_25d_gate": {
                            "success": True, "total_return": 0.01, "max_drawdown": -0.02,
                            "sharpe_ratio": 0.5, "volatility": 0.1,
                        },
                        "execution_diagnostics": {"cost": {"turnover": 1000, "fees_total": 1, "slippage_cost_abs": 2}},
                    },
                }
            },
        }

    payload = module.build_cost_sensitivity_report(
        plan_root=plan_root,
        calendar_path=calendar,
        daily_root=daily_root,
        window_end="2026-01-02",
        trader_types=["default"],
        horizons=[1],
        evaluator=fake_evaluator,
    )

    liquidity = payload["liquidity_facts"]
    assert liquidity["inventory"]["plan_days"] == 1
    assert liquidity["inventory"]["orders_total"] == 1
    assert liquidity["coverage"]["orders_with_t_plus_1_daily_bar"] == 1
    assert liquidity["participation_rate_bps"]["p50"] == 1000 / (100 * 100) * 10000
    assert len(calls) == 3
    assert all(call["window_end"] == "2026-01-02" for call in calls)
    assert all(call["write"] is False for call in calls)
    assert all(call["pandera_enabled"] is False for call in calls)
    assert all(call["trajectory_output_dir"] is None for call in calls)
    assert payload["status"] == "ok"
    metrics = payload["cost_scenarios"][0]["offline_eval"]["results"][0]["metrics"]
    assert metrics["sharpe_ratio"] == 0.5
    assert metrics["volatility"] == 0.1


def test_cost_sensitivity_reads_trader_scoped_replay_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_module()
    from zservices.trading import trading_plan_offline_evaluation_service as offline_eval

    monkeypatch.setattr(offline_eval, "get_calendar_service", lambda: SimpleNamespace(is_trading_day=lambda _: True))
    plan_root = tmp_path / "plans"
    plan_dir = plan_root / "2026-01-02"
    plan_dir.mkdir(parents=True)
    (plan_dir / "trading_plan_stable.json").write_text(
        json.dumps(
            {
                "trading_plan": {
                    "orders": [
                        {"symbol": "000001.SZ", "action": "buy", "quantity": 1000, "price": 10, "value": 10000}
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("cal_date,is_open\n20260102,1\n20260105,1\n", encoding="utf-8")
    daily_root = tmp_path / "daily"
    daily_root.mkdir()
    (daily_root / "000001.SZ_stock_daily.csv").write_text(
        "trade_date,symbol,open,high,low,close,pct_chg,volume,amount\n"
        "2026-01-05,000001.SZ,10,10.5,9.5,10.2,2,100,1000\n",
        encoding="utf-8",
    )

    evaluated_windows: list[object] = []

    def evaluator(**kwargs: object) -> Mapping[str, object]:
        evaluated_windows.append(kwargs["window_end"])
        if len(evaluated_windows) == 1:
            (plan_root / "2026-01-05").mkdir()
        return {
            "window_end": kwargs["window_end"],
            "results": {
                "stable__1": {
                    "trader_type": "stable",
                    "horizon": 1,
                    "candidate": {"metrics": {"success": True, "total_return": 0.01, "max_drawdown": -0.02}},
                }
            }
        }

    payload = module.build_cost_sensitivity_report(
        plan_root=plan_root,
        calendar_path=calendar,
        daily_root=daily_root,
        trader_types=["stable"],
        horizons=[1],
        evaluator=evaluator,
    )

    inventory = payload["liquidity_facts"]["inventory"]
    assert payload["status"] == "ok"
    assert payload["inputs"]["window_end"] == "2026-01-02"
    assert evaluated_windows == ["2026-01-02"] * 3
    assert inventory["orders_total"] == 1
    assert payload["liquidity_facts"]["coverage"]["orders_with_t_plus_1_daily_bar"] == 1


@pytest.mark.parametrize(
    ("case", "expected_status", "sensitivity_supported"),
    [
        ("valid", "ok", True),
        ("failed", "unavailable", False),
        ("empty", "unavailable", False),
        ("partial_scenario", "partial", False),
        ("missing_trader", "partial", False),
        ("missing_metric", "unavailable", False),
        ("nonfinite", "unavailable", False),
        ("window_drift", "partial", False),
        ("unknown_trader", "unavailable", False),
        ("single_scenario", "ok", False),
        ("duplicate_slippage", "ok", False),
        ("no_scenarios", "unavailable", False),
    ],
)
def test_cost_sensitivity_reports_actual_evidence_availability(
    tmp_path: Path, case: str, expected_status: str, sensitivity_supported: bool
) -> None:
    module = _load_module()
    root = tmp_path / "plans"
    root.mkdir()
    daily = tmp_path / "daily"
    daily.mkdir()
    calendar = tmp_path / "calendar.csv"
    calendar.write_text("cal_date,is_open\n20260102,1\n", encoding="utf-8")
    calls: list[Mapping[str, object]] = []

    def evaluator(**kwargs: object) -> Mapping[str, object]:
        calls.append(kwargs)
        if case == "empty":
            return {"results": {}}
        metrics: dict[str, object] = {"success": True, "total_return": 0.01, "max_drawdown": -0.02}
        if case == "failed" or case == "partial_scenario" and kwargs["slippage"] == 0.0005:
            metrics = {"success": False, "reason": "market_data_insufficient_bars"}
        elif case == "missing_metric":
            metrics.pop("max_drawdown")
        elif case == "nonfinite":
            metrics["max_drawdown"] = float("nan")
        trader = "unknown" if case == "unknown_trader" else "stable"
        return {
            "window_end": "2026-01-05" if case == "window_drift" and kwargs["slippage"] == 0.0005 else "2026-01-02",
            "results": {
                "stable__25": {"trader_type": trader, "horizon": 25, "candidate": {"metrics": metrics}}
            }
        }

    bps = [2.0, 5.0]
    if case == "single_scenario":
        bps = [2.0]
    elif case == "duplicate_slippage":
        bps = [2.0, 2.0]
    elif case == "no_scenarios":
        bps = []
    payload = module.build_cost_sensitivity_report(
        plan_root=root, calendar_path=calendar, daily_root=daily, horizons=[25],
        window_end="2026-01-02",
        trader_types=["stable", "trend"] if case == "missing_trader" else ["stable"],
        slippage_bps=bps, evaluator=evaluator,
    )
    assert payload["status"] == expected_status
    claim = "按同一批计划目标信号重新模拟撮合，比较不同恒定滑点假设对回测指标的影响。"
    boundary = payload["conclusion_boundary"]
    assert (claim in boundary["supported_by_data"]) is sensitivity_supported
    assert (claim in boundary["not_supported_by_data"]) is not sensitivity_supported
    assert payload["liquidity_facts"]["inventory"]["orders_total"] == 0
    assert all(call["write"] is False and call["trajectory_output_dir"] is None for call in calls)
    if case == "failed":
        assert payload["cost_scenarios"][0]["offline_eval"]["results"][0]["metrics"]["reason"] == (
            "market_data_insufficient_bars"
        )
    assert sorted(path.name for path in tmp_path.iterdir()) == ["calendar.csv", "daily", "plans"]
