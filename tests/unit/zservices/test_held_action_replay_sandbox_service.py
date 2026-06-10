"""
文件路径：tests/unit/zservices/test_held_action_replay_sandbox_service.py
文件名：test_held_action_replay_sandbox_service.py
文件职责：
- 保护 held_action replay sandbox 的最小编排契约；
- 确保隔离 replay / paper / account_snapshot / evidence 链路不会误写正式账本。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_build_isolated_account_snapshots_from_portfolio_history_writes_history_and_last(tmp_path: Path) -> None:
    from zservices.trading.held_action_replay_sandbox_service import (
        build_isolated_account_snapshots_from_portfolio_history,
    )

    snapshot_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    out = build_isolated_account_snapshots_from_portfolio_history(
        portfolio_history=[
            {
                "date": "2026-01-05",
                "portfolio_value": 100000.0,
                "cash": 90000.0,
                "positions": {"000001.SZ": 1000.0},
            },
            {
                "date": "2026-01-06",
                "portfolio_value": 101500.0,
                "cash": 91000.0,
                "positions": {"000001.SZ": 1000.0, "000002.SZ": 500.0},
            },
        ],
        order_history=[
            {
                "asset_id": "000001.SZ",
                "side": "buy",
                "executed_quantity": 1000.0,
                "executed_price": 10.5,
                "engine_trading_date": "2026-01-05",
                "timestamp": "2026-01-05T09:30:00",
                "order_id": "o1",
            },
            {
                "asset_id": "000002.SZ",
                "side": "buy",
                "executed_quantity": 500.0,
                "executed_price": 20.0,
                "engine_trading_date": "2026-01-06",
                "timestamp": "2026-01-06T09:31:00",
                "order_id": "o2",
            },
        ],
        snapshot_root=snapshot_root,
        trace_id="demo_trace",
        paper_payload_path="runtime_data/demo/paper_trading_last.json",
        owner_trader="trend",
    )

    assert out["status"] == "ok"
    assert out["snapshot_count"] == 2
    assert out["seat_ledger_count"] == 2
    latest = json.loads((snapshot_root.parent / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert latest["as_of_date"] == "2026-01-06"
    assert latest["positions_schema_version"] == "account_positions_v1"
    assert latest["positions"]["000002.SZ"]["shares"] == 500.0
    assert latest["positions"]["000002.SZ"]["seat_holdings"][0]["seat_id"] == "trend"
    assert latest["positions"]["000002.SZ"]["seat_holdings"][0]["purchase_lots"][0]["buy_date"] == "2026-01-06"
    assert latest["positions"]["000002.SZ"]["seat_holdings"][0]["locked_shares_today"] == 500.0
    seat_ledger = json.loads(
        (snapshot_root.parent / "seat_ledger_history" / "2026-01-06_seat_ledger.json").read_text(encoding="utf-8")
    )
    assert seat_ledger["seats"]["trend"]["positions"]["000002.SZ"]["shares_total"] == 500.0
    assert seat_ledger["seats"]["trend"]["positions"]["000002.SZ"]["purchase_lots"][0]["buy_date"] == "2026-01-06"


def test_build_isolated_account_snapshots_from_portfolio_history_seeds_named_seats_for_default_owner(
    tmp_path: Path,
) -> None:
    from zservices.trading.held_action_replay_sandbox_service import (
        build_isolated_account_snapshots_from_portfolio_history,
    )

    snapshot_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    out = build_isolated_account_snapshots_from_portfolio_history(
        portfolio_history=[
            {
                "date": "2026-01-05",
                "portfolio_value": 100000.0,
                "cash": 85000.0,
                "positions": {"000001.SZ": 1000.0},
            }
        ],
        order_history=[],
        snapshot_root=snapshot_root,
        trace_id="demo_trace_default",
        paper_payload_path="runtime_data/demo/paper_trading_last.json",
        owner_trader="default",
    )

    assert out["status"] == "ok"
    latest = json.loads((snapshot_root.parent / "account_snapshot_last.json").read_text(encoding="utf-8"))
    seat_cash_by_id = latest.get("seat_cash_by_id") or {}
    assert set(seat_cash_by_id.keys()) >= {"stable", "trend", "opportunistic", "explorer"}
    assert "default" not in seat_cash_by_id
    holding = latest["positions"]["000001.SZ"]["seat_holdings"][0]
    assert holding["seat_id"] == "legacy_unassigned"
    assert latest["evidence"]["snapshot_owner_mode"] == "default_owner_fallback_to_legacy_unassigned"
    seat_ledger = json.loads(
        (snapshot_root.parent / "seat_ledger_history" / "2026-01-05_seat_ledger.json").read_text(encoding="utf-8")
    )
    assert set((seat_ledger.get("seats") or {}).keys()) >= {
        "stable",
        "trend",
        "opportunistic",
        "explorer",
        "legacy_unassigned",
    }


def test_run_held_action_replay_sandbox_orchestrates_roundtrip(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    calls: dict[str, list[dict]] = {"replay": [], "paper": [], "evidence": []}

    def _fake_replay(**kwargs):
        calls["replay"].append(dict(kwargs))
        trace_id = str(kwargs.get("trace_id") or "")
        if trace_id.endswith("__round1"):
            root = tmp_path / "sandbox" / "trace_demo" / "round1" / "generated_plans" / "fp1"
        else:
            root = tmp_path / "sandbox" / "trace_demo" / "round2" / "generated_plans" / "fp2"
        root.mkdir(parents=True, exist_ok=True)
        return {
            "status": "prepare_only",
            "results": {
                "effective_plan_root": root.as_posix(),
                "selected_window_ends": ["2026-01-06"],
            },
        }

    def _fake_paper(**kwargs):
        calls["paper"].append(dict(kwargs))
        return {
            "status": "ok",
            "window_end": "2026-01-06",
            "inputs": {
                "plan_root": str(kwargs.get("plan_root") or ""),
                "plan_days_available": 2,
                "calendar_days_available": 20,
            },
            "result": {
                "portfolio_history": [
                    {
                        "date": "2026-01-05",
                        "portfolio_value": 100000.0,
                        "cash": 90000.0,
                        "positions": {"000001.SZ": 1000.0},
                    },
                    {
                        "date": "2026-01-06",
                        "portfolio_value": 101000.0,
                        "cash": 91000.0,
                        "positions": {"000001.SZ": 1000.0},
                    },
                ],
                "trade_history": [{"symbol": "000001.SZ", "action": "buy"}],
                "order_history": [
                    {
                        "asset_id": "000001.SZ",
                        "side": "buy",
                        "executed_quantity": 1000.0,
                        "executed_price": 10.5,
                        "engine_trading_date": "2026-01-05",
                        "timestamp": "2026-01-05T09:30:00",
                        "order_id": "o1",
                    }
                ],
                "execution_diagnostics": {
                    "signals_window": {
                        "days_total": 2,
                        "days_with_any_signal": 1,
                    },
                    "signals_last_day": {
                        "nonzero_count": 1,
                    },
                    "cash_utilization": {
                        "avg_cash_ratio": 0.905,
                        "avg_invested_ratio": 0.095,
                    },
                    "plan_coverage": {
                        "window_start": "2026-01-05",
                        "window_end": "2026-01-06",
                    },
                    "hints": ["窗口平均现金占比偏高。"],
                },
            },
        }

    def _fake_evidence(**kwargs):
        calls["evidence"].append(dict(kwargs))
        output_root = Path(str(kwargs["output_root"]))
        return {
            "status": "ok",
            "summary": {"headline": "扫描 2 个交易日，held 动作 1 条，同向候选 1 条"},
            "artifacts": {
                "last_path": (output_root / "tmp" / "held_action_formal_candidate_evidence_last.json").as_posix()
            },
        }

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", _fake_replay)
    monkeypatch.setattr(svc, "generate_paper_trading_last_report", _fake_paper)
    monkeypatch.setattr(svc, "generate_held_action_formal_candidate_evidence", _fake_evidence)

    out = svc.run_held_action_replay_sandbox(
        start_date="2026-01-05",
        end_date="2026-01-06",
        plan_root="runtime_data/reset_archives/demo/reports__trader_plans",
        round1_replay_mode="historical_artifacts_only",
        snapshot_root="runtime_data/stock_selection_history",
        sandbox_root_base=str(tmp_path / "sandbox"),
        paper_trader_type="trend",
        trace_id="trace_demo",
    )

    assert out["status"] == "ok"
    assert len(calls["replay"]) == 2
    assert calls["replay"][0]["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert calls["replay"][1]["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert calls["replay"][0]["replay_mode"] == "historical_artifacts_only"
    assert calls["replay"][1]["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert calls["replay"][1]["account_snapshot_root"].endswith("account_snapshot_history")
    assert calls["replay"][1]["research_experiment_flags"] == {"opportunistic_research_candidate_a": False}
    assert calls["paper"][0]["trader_type"] == "trend"
    assert calls["paper"][0]["apply_epoch_reset"] is False
    assert calls["evidence"][0]["reports_root_contexts"]
    context = next(iter(calls["evidence"][0]["reports_root_contexts"].values()))
    assert context["source_lane"] == "replay"
    assert context["trace_id"] == "trace_demo"
    assert out["paper_trading"]["trade_count"] == 1
    assert out["paper_trading"]["paper_trader_type"] == "trend"
    assert out["paper_trading"]["portfolio_nonzero_position_days"] == 2
    assert out["paper_trading"]["signals_days_with_any_signal"] == 1
    assert out["paper_trading"]["root_cause_tags"] == []
    assert out["inputs"]["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert out["inputs"]["round1_replay_mode"] == "historical_artifacts_only"
    assert out["inputs"]["round2_research_experiment_flags"] == {
        "opportunistic_research_candidate_a": False
    }
    assert (tmp_path / "sandbox" / "trace_demo" / "paper" / "paper_trading_last.json").exists()
    assert (tmp_path / "sandbox" / "trace_demo" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json").exists()
    assert (tmp_path / "sandbox" / "trace_demo" / "accounting" / "seat_ledger_history" / "2026-01-06_seat_ledger.json").exists()


def test_run_held_action_replay_sandbox_can_enable_candidate_a(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    calls: dict[str, list[dict]] = {"replay": []}

    def _fake_replay(**kwargs):
        calls["replay"].append(dict(kwargs))
        trace_id = str(kwargs.get("trace_id") or "")
        root = tmp_path / "sandbox" / "trace_demo" / ("round1" if trace_id.endswith("__round1") else "round2")
        root.mkdir(parents=True, exist_ok=True)
        return {
            "status": "prepare_only",
            "results": {
                "effective_plan_root": root.as_posix(),
                "selected_window_ends": ["2026-01-06"],
            },
        }

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", _fake_replay)
    monkeypatch.setattr(
        svc,
        "generate_paper_trading_last_report",
        lambda **kwargs: {
            "status": "ok",
            "window_end": "2026-01-06",
            "inputs": {"plan_root": str(kwargs.get("plan_root") or "")},
            "result": {"portfolio_history": [], "order_history": [], "trade_history": []},
        },
    )
    monkeypatch.setattr(
        svc,
        "generate_held_action_formal_candidate_evidence",
        lambda **kwargs: {"status": "ok", "summary": {}, "artifacts": {}},
    )

    out = svc.run_held_action_replay_sandbox(
        start_date="2026-01-05",
        end_date="2026-01-06",
        sandbox_root_base=str(tmp_path / "sandbox"),
        trace_id="trace_demo",
        enable_opportunistic_research_candidate_a=True,
    )

    assert calls["replay"][1]["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }
    assert out["inputs"]["round2_research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }


@pytest.mark.parametrize(
    "sandbox_root_base, trace_id, protected_root",
    [
        ("reports/trader_plans", "demo_trace", "formal_trading_plan_root"),
        ("runtime_data", "accounting", "formal_accounting_root"),
    ],
)
def test_run_held_action_replay_sandbox_rejects_formal_sandbox_root(
    sandbox_root_base: str,
    trace_id: str,
    protected_root: str,
    monkeypatch,
) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    def _unexpected_replay(**kwargs):
        raise AssertionError(f"replay should not be called: {kwargs}")

    monkeypatch.setattr(svc, "generate_production_aligned_replay_report", _unexpected_replay)

    with pytest.raises(ValueError) as excinfo:
        svc.run_held_action_replay_sandbox(
            start_date="2026-01-05",
            end_date="2026-01-06",
            sandbox_root_base=sandbox_root_base,
            trace_id=trace_id,
        )

    message = str(excinfo.value)
    assert "held_action_replay_sandbox_root_points_to_formal_root" in message
    assert protected_root in message
