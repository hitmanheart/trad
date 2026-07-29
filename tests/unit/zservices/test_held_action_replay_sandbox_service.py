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


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_paper_diagnostics_keeps_legacy_valid_decision_coverage_unknown() -> None:
    from zservices.trading.held_action_replay_sandbox_service import (
        _build_paper_diagnostics_summary,
    )

    summary = _build_paper_diagnostics_summary(
        {
            "status": "ok",
            "inputs": {},
            "result": {
                "execution_diagnostics": {
                    "signals_window": {
                        "days_total": 25,
                        "days_with_any_signal": 25,
                    }
                }
            },
        }
    )

    assert summary["signals_days_with_any_signal"] == 25
    assert summary["signals_days_with_valid_decision"] is None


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


def test_build_isolated_account_snapshots_from_portfolio_history_rejects_default_owner(
    tmp_path: Path,
) -> None:
    from zservices.trading.held_action_replay_sandbox_service import (
        build_isolated_account_snapshots_from_portfolio_history,
    )

    snapshot_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    with pytest.raises(ValueError, match="held_action_replay_owner_trader_default_not_allowed"):
        build_isolated_account_snapshots_from_portfolio_history(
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


def test_build_isolated_account_snapshots_supports_formal_named_cash_seed(
    tmp_path: Path,
) -> None:
    from zservices.trading.held_action_replay_sandbox_service import (
        build_isolated_account_snapshots_from_portfolio_history,
    )

    snapshot_root = tmp_path / "sandbox" / "accounting" / "account_snapshot_history"
    build_isolated_account_snapshots_from_portfolio_history(
        portfolio_history=[
            {
                "date": "2026-01-05",
                "portfolio_value": 100000.0,
                "cash": 100000.0,
                "positions": {},
            }
        ],
        order_history=[],
        snapshot_root=snapshot_root,
        trace_id="team_seed_trace",
        paper_payload_path="runtime_data/demo/paper_trading_last.json",
        owner_trader="stable",
        cash_allocation_mode="formal_named_seed_from_cash_v1",
    )

    latest = json.loads((snapshot_root.parent / "account_snapshot_last.json").read_text(encoding="utf-8"))
    assert latest["evidence"]["seat_cash_mode"] == "formal_named_seed_from_cash_v1"
    assert latest["seat_cash_by_id"] == {
        "explorer": 22500.0,
        "opportunistic": 22500.0,
        "stable": 22500.0,
        "trend": 22500.0,
    }


def test_run_held_action_replay_sandbox_orchestrates_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    calls: dict[str, list[dict[str, object]]] = {"replay": [], "paper": [], "evidence": []}

    def _fake_replay(**kwargs: object) -> dict[str, object]:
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

    def _fake_paper(**kwargs: object) -> dict[str, object]:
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

    def _fake_evidence(**kwargs: object) -> dict[str, object]:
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
    monkeypatch.setattr(svc, "_load_trading_days", lambda **_kwargs: ["2026-01-05", "2026-01-06"])
    monkeypatch.setattr(
        svc,
        "build_research_account_snapshots",
        lambda **_kwargs: {"account_snapshot_root": (tmp_path / "sandbox" / "trace_demo" / "round1_account").as_posix()},
    )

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
    first_replay = _require_mapping(calls["replay"][0])
    second_replay = _require_mapping(calls["replay"][1])
    paper_call = _require_mapping(calls["paper"][0])
    evidence_call = _require_mapping(calls["evidence"][0])
    assert first_replay["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert second_replay["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert first_replay["replay_mode"] == "historical_artifacts_only"
    assert first_replay["alignment_mode"] == "historical-baseline"
    assert first_replay["account_snapshot_root"] is None
    assert second_replay["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert second_replay["alignment_mode"] == "formal-current"
    assert str(second_replay["account_snapshot_root"]).endswith("account_snapshot_history")
    assert second_replay["research_experiment_flags"] == {"opportunistic_research_candidate_a": False}
    assert paper_call["trader_type"] == "trend"
    assert paper_call["apply_epoch_reset"] is False
    reports_root_contexts = _require_mapping(evidence_call["reports_root_contexts"])
    assert reports_root_contexts
    context = _require_mapping(next(iter(reports_root_contexts.values())))
    assert context["source_lane"] == "replay"
    assert context["trace_id"] == "trace_demo"
    paper_trading = _require_mapping(out["paper_trading"])
    inputs = _require_mapping(out["inputs"])
    assert paper_trading["trade_count"] == 1
    assert paper_trading["paper_trader_type"] == "trend"
    assert paper_trading["portfolio_nonzero_position_days"] == 2
    assert paper_trading["signals_days_with_any_signal"] == 1
    assert paper_trading["root_cause_tags"] == []
    assert inputs["plan_root"] == "runtime_data/reset_archives/demo/reports__trader_plans"
    assert inputs["round1_replay_mode"] == "historical_artifacts_only"
    assert inputs["round2_research_experiment_flags"] == {
        "opportunistic_research_candidate_a": False
    }
    assert (tmp_path / "sandbox" / "trace_demo" / "paper" / "paper_trading_last.json").exists()
    assert (tmp_path / "sandbox" / "trace_demo" / "accounting" / "account_snapshot_history" / "2026-01-06_account_snapshot.json").exists()
    assert (tmp_path / "sandbox" / "trace_demo" / "accounting" / "seat_ledger_history" / "2026-01-06_seat_ledger.json").exists()


def test_run_held_action_replay_sandbox_can_enable_candidate_a(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    calls: dict[str, list[dict[str, object]]] = {"replay": []}

    def _fake_replay(**kwargs: object) -> dict[str, object]:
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
    monkeypatch.setattr(svc, "_load_trading_days", lambda **_kwargs: ["2026-01-05", "2026-01-06"])
    monkeypatch.setattr(
        svc,
        "build_research_account_snapshots",
        lambda **_kwargs: {"account_snapshot_root": (tmp_path / "sandbox" / "trace_demo" / "round1_account").as_posix()},
    )

    def _fake_paper(**kwargs: object) -> dict[str, object]:
        return {
            "status": "ok",
            "window_end": "2026-01-06",
            "inputs": {"plan_root": str(kwargs.get("plan_root") or "")},
            "result": {"portfolio_history": [], "order_history": [], "trade_history": []},
        }

    def _fake_evidence(**_kwargs: object) -> dict[str, object]:
        return {"status": "ok", "summary": {}, "artifacts": {}}

    monkeypatch.setattr(svc, "generate_paper_trading_last_report", _fake_paper)
    monkeypatch.setattr(svc, "generate_held_action_formal_candidate_evidence", _fake_evidence)

    out = svc.run_held_action_replay_sandbox(
        start_date="2026-01-05",
        end_date="2026-01-06",
        sandbox_root_base=str(tmp_path / "sandbox"),
        trace_id="trace_demo",
        paper_trader_type="opportunistic",
        enable_opportunistic_research_candidate_a=True,
    )

    first_replay = _require_mapping(calls["replay"][0])
    second_replay = _require_mapping(calls["replay"][1])
    assert first_replay["alignment_mode"] == "formal-current"
    assert str(first_replay["account_snapshot_root"]).endswith("round1_account")
    assert second_replay["alignment_mode"] == "formal-current"
    assert second_replay["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }
    inputs = _require_mapping(out["inputs"])
    assert inputs["round2_research_experiment_flags"] == {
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
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.held_action_replay_sandbox_service as svc

    def _unexpected_replay(**kwargs: object) -> object:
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
