"""
文件路径：tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py
文件名：test_run_raw_intent_vs_formal_long_window_compare.py
文件职责：
- 验证 raw-intent vs formal 长窗对比工具走“研究账户 -> round1 -> paper -> round2 -> compare”链路；
- 验证工具不会直接依赖正式计划落盘，而是基于隔离研究根做最终 formal / raw 对比。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tools import run_raw_intent_vs_formal_long_window_compare as m


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_run_raw_intent_vs_formal_long_window_compare_uses_two_round_research_chain(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    monkeypatch.setattr(
        m,
        "_build_research_account_snapshots",
        lambda **kwargs: {
            "enabled": True,
            "account_snapshot_root": "runtime_data/research_accounts/demo",
            "snapshot_count": len(kwargs.get("days") or []),
        },
    )

    replay_calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs):
        replay_calls.append(dict(kwargs))
        trace_id = str(kwargs.get("trace_id") or "")
        if trace_id.endswith("__round1"):
            root = tmp_path / "sandbox" / "round1" / "generated_plans" / "fp1"
        else:
            root = tmp_path / "sandbox" / "round2" / "generated_plans" / "fp2"
            _write_json(
                root / "2026-03-03" / "trading_plan_default.json",
                {
                    "trading_plan": {"status": "ok"},
                    "diagnostics": {
                        "reason": "ok",
                        "team_seat_budget": {
                            "evidence_source_summary": {
                                "risk_hard_limits": {
                                    "status": "risk_capped",
                                    "global_risk_blocked": True,
                                    "permission_mode": "sell_only",
                                }
                            },
                            "change_reason_summary": {
                                "top_constraint_reasons": [
                                    {"reason": "global_risk_blocked", "seat_count": 4}
                                ]
                            },
                        },
                    },
                },
            )
            _write_json(
                root / "2026-03-04" / "trading_plan_default.json",
                {
                    "trading_plan": {"status": "no_signals"},
                    "diagnostics": {
                        "reason": "no_trader_signals",
                        "team_seat_budget": {
                            "evidence_source_summary": {
                                "risk_hard_limits": {
                                    "status": "risk_capped",
                                    "global_risk_blocked": False,
                                    "permission_mode": "capped_reentry",
                                }
                            },
                            "change_reason_summary": {
                                "top_constraint_reasons": [
                                    {"reason": "no_owned_signals_today", "seat_count": 2}
                                ]
                            },
                        },
                    },
                },
            )
        return {
            "status": "prepare_only",
            "results": {
                "effective_plan_root": str(root).replace("\\", "/"),
            },
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)

    paper_calls: list[dict[str, object]] = []

    def _fake_paper(**kwargs):
        paper_calls.append(dict(kwargs))
        plan_root = str(kwargs.get("plan_root") or "")
        if "round1/generated_plans/fp1" in plan_root:
            return {
                "status": "ok",
                "window_end": "2026-03-04",
                "result": {
                    "metrics_basic": {
                        "total_return": 0.01,
                        "final_value": 101000.0,
                        "max_drawdown": -0.02,
                        "sharpe_ratio": 1.0,
                        "trade_count": 3,
                    },
                    "execution_diagnostics": {
                        "cash_utilization": {
                            "avg_invested_ratio": 0.60,
                            "avg_cash_ratio": 0.40,
                        },
                        "plan_coverage": {
                            "plan_coverage_ratio": 1.0,
                            "window_start": "2026-03-03",
                            "window_end": "2026-03-04",
                        },
                    },
                    "portfolio_history": [
                        {
                            "date": "2026-03-03",
                            "cash": 100000.0,
                            "portfolio_value": 100000.0,
                            "peak_portfolio_value": 100000.0,
                            "positions": {},
                        },
                        {
                            "date": "2026-03-04",
                            "cash": 90000.0,
                            "portfolio_value": 101000.0,
                            "peak_portfolio_value": 101000.0,
                            "positions": {"AAA": 100.0},
                        }
                    ],
                    "order_history": [],
                },
            }
        if "compare/formal_resolved" in plan_root:
            return {
                "status": "ok",
                "window_end": "2026-03-04",
                "result": {
                    "metrics_basic": {
                        "total_return": 0.03,
                        "final_value": 103000.0,
                        "max_drawdown": -0.04,
                        "sharpe_ratio": 1.1,
                        "trade_count": 5,
                    },
                "execution_diagnostics": {
                    "cash_utilization": {
                        "avg_invested_ratio": 0.72,
                        "avg_cash_ratio": 0.28,
                    },
                        "plan_coverage": {
                            "plan_coverage_ratio": 1.0,
                            "window_start": "2026-03-03",
                            "window_end": "2026-03-04",
                        },
                    },
                    "portfolio_history": [
                        {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                        {"date": "2026-03-04", "positions": {"AAA": 100.0}, "cash": 92000.0, "portfolio_value": 103000.0},
                    ],
                },
            }
        return {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.05,
                    "final_value": 105000.0,
                    "max_drawdown": -0.06,
                    "sharpe_ratio": 0.9,
                    "trade_count": 8,
                },
                "execution_diagnostics": {
                    "cash_utilization": {
                        "avg_invested_ratio": 0.85,
                        "avg_cash_ratio": 0.15,
                    },
                    "plan_coverage": {
                        "plan_coverage_ratio": 1.0,
                        "window_start": "2026-03-03",
                        "window_end": "2026-03-04",
                    },
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                    {"date": "2026-03-04", "positions": {}, "cash": 95000.0, "portfolio_value": 105000.0},
                ],
            },
        }

    monkeypatch.setattr(m, "generate_paper_trading_last_report", _fake_paper)

    snapshot_build_calls: list[dict[str, object]] = []

    def _fake_snapshot_build(**kwargs):
        snapshot_build_calls.append(dict(kwargs))
        snapshot_root = Path(str(kwargs.get("snapshot_root") or ""))
        _write_json(
            snapshot_root / "2026-03-03_account_snapshot.json",
            {
                "as_of_date": "2026-03-03",
                "cash": 100000.0,
                "current_portfolio_value": 100000.0,
                "positions": {},
            },
        )
        _write_json(
            snapshot_root / "2026-03-04_account_snapshot.json",
            {
                "as_of_date": "2026-03-04",
                "cash": 90000.0,
                "current_portfolio_value": 101000.0,
                "positions": {"AAA": {"shares": 100.0}},
            },
        )
        return {
            "status": "ok",
            "snapshot_root": str(kwargs.get("snapshot_root") or ""),
            "snapshot_count": 2,
        }

    monkeypatch.setattr(m, "build_isolated_account_snapshots_from_portfolio_history", _fake_snapshot_build)

    adapter_calls: list[dict[str, object]] = []

    def _fake_adapter(**kwargs):
        adapter_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "sandbox_plan_root": str(kwargs.get("sandbox_plan_root") or ""),
            "formal_resolved_plan_root": str(kwargs.get("formal_resolved_plan_root") or ""),
            "counts": {"written": 2},
        }

    monkeypatch.setattr(m, "build_raw_trader_plan_sandbox", _fake_adapter)

    monkeypatch.setattr(
        "sys.argv",
        [
            "run_raw_intent_vs_formal_long_window_compare.py",
            "--start-date",
            "2026-03-03",
            "--end-date",
            "2026-03-04",
            "--snapshot-root",
            str(snapshot_root),
            "--sandbox-root",
            "sandbox",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert len(replay_calls) == 2
    assert replay_calls[0]["account_snapshot_root"] == "runtime_data/research_accounts/demo"
    assert str(replay_calls[1]["account_snapshot_root"]).endswith("sandbox/round2/accounting/account_snapshot_history")
    assert replay_calls[0]["prepare_only"] is True
    assert replay_calls[1]["prepare_only"] is True
    assert snapshot_build_calls
    assert str(snapshot_build_calls[0]["snapshot_root"]).endswith("sandbox/round2/accounting/account_snapshot_history")
    assert adapter_calls
    assert str(adapter_calls[0]["source_plan_root"]).endswith("sandbox/round2/generated_plans/fp2")
    assert str(adapter_calls[0]["formal_resolved_plan_root"]).endswith("sandbox/compare/formal_resolved")
    assert str(adapter_calls[0]["sandbox_plan_root"]).endswith("sandbox/compare/raw_intent")
    compare_calls = [call for call in paper_calls if "compare/" in str(call.get("plan_root") or "")]
    assert len(compare_calls) == 2
    assert all(int(call["horizon"]) == 2 for call in paper_calls)
    assert all(str(call.get("initial_account_snapshot_path") or "").endswith("sandbox/round2/accounting/account_snapshot_history/2026-03-03_account_snapshot.json") for call in compare_calls)

    out_path = tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json"
    assert out_path.exists()
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["compare"]["headline"] == "RAW 长窗收益高于 formal"
    assert payload["compare"]["total_return_delta_raw_minus_formal"] == pytest.approx(0.02)
    blockers = payload["diagnostics"]["formal_generation_blockers"]
    assert blockers["global_risk_blocked_days_count"] == 1
    assert blockers["no_signals_days_count"] == 1
    assert blockers["permission_mode_counts"] == {"capped_reentry": 1, "sell_only": 1}
    assert payload["diagnostics"]["round2_snapshot_build_monitor"]["missing_snapshot_days_count"] == 0
    assert payload["diagnostics"]["formal_account_update_monitor"]["days_with_orders"] == 0
    assert payload["diagnostics"]["formal_account_update_monitor"]["days_with_position_change"] == 1
    drift = payload["diagnostics"]["formal_vs_round2_snapshot_drift"]
    assert drift["checked_days"] == 2
    assert drift["missing_snapshot_days_count"] == 0
    assert drift["drift_day_count"] == 1
    assert drift["first_drift_day"] == "2026-03-04"
    assert drift["drift_issue_counts"] == {"cash_drift": 1, "value_drift": 1}
