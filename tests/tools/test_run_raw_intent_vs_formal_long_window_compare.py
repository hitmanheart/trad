"""
文件路径：tests/tools/test_run_raw_intent_vs_formal_long_window_compare.py
文件名：test_run_raw_intent_vs_formal_long_window_compare.py
文件职责：
- 验证 raw-intent vs formal 长窗对比工具走"研究账户 -> round1 -> paper -> round2 -> compare"链路；
- 验证工具不会直接依赖正式计划落盘，而是基于隔离研究根做最终 formal / raw 对比。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tools import run_raw_intent_vs_formal_long_window_compare as m


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _as_int(value: object, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return default
    return default


def _install_auto_bootstrap_current_incumbents_source(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tmp_path: Path,
) -> None:
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")

    def _fake_auto_bootstrap(**kwargs):
        source_path = Path(str(kwargs.get("sandbox_root") or "sandbox")) / "_launcher" / "current_incumbents_source.json"
        _write_json(
            source_path,
            {
                "current_incumbents_snapshot": {
                    "generated_at": "2026-03-02T12:00:00+00:00",
                    "stock_selector": {
                        "status": "ok",
                        "version_id": "selector_demo",
                        "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
                        "manifest_exists": True,
                        "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
                    },
                    "rl_incumbents": {
                        "status": "ok",
                        "updated_at_utc": "2026-03-02T12:00:00+00:00",
                        "by_trader": {
                            "stable": {
                                "status": "ok",
                                "artifact_id": "stable_rl_demo",
                                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                                "manifest_exists": True,
                                "updated_at_utc": "2026-03-02T12:00:00+00:00",
                                "as_of_date": "2026-03-02",
                            }
                        },
                    },
                },
                "source_mode": "auto_live_snapshot_at_launch",
                "facts_only": True,
            },
        )
        return source_path

    monkeypatch.setattr(m, "_materialize_auto_bootstrap_current_incumbents_source", _fake_auto_bootstrap)


def _seed_existing_bootstrap_artifacts(
    *,
    tmp_path: Path,
    sandbox_name: str = "sandbox",
) -> None:
    sandbox_root = tmp_path / sandbox_name
    source_path = sandbox_root / "_launcher" / "current_incumbents_source.json"
    snapshot_path = sandbox_root / "_frozen_incumbents" / "current_incumbents_snapshot.json"
    registry_path = sandbox_root / "_frozen_incumbents" / "trader_rl_incumbent_registry.json"
    snapshot_payload = {
        "generated_at": "2026-03-02T12:00:00+00:00",
        "stock_selector": {
            "status": "ok",
            "version_id": "selector_demo",
            "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
            "manifest_exists": True,
            "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
        },
        "rl_incumbents": {
            "status": "ok",
            "updated_at_utc": "2026-03-02T12:00:00+00:00",
            "by_trader": {
                "stable": {
                    "status": "ok",
                    "artifact_id": "stable_rl_demo",
                    "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                    "manifest_exists": True,
                    "updated_at_utc": "2026-03-02T12:00:00+00:00",
                    "as_of_date": "2026-03-02",
                }
            },
        },
    }
    registry_payload = {
        "updated_at_utc": "2026-03-02T12:00:00+00:00",
        "incumbents": {
            "stable": {
                "artifact_id": "stable_rl_demo",
                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                "updated_at_utc": "2026-03-02T12:00:00+00:00",
                "as_of_date": "2026-03-02",
            }
        },
        "facts_only": True,
    }
    _write_json(
        source_path,
        {
            "current_incumbents_snapshot": snapshot_payload,
            "source_mode": "auto_live_snapshot_at_launch",
            "facts_only": True,
        },
    )
    _write_json(snapshot_path, snapshot_payload)
    _write_json(registry_path, registry_payload)


def test_prepare_segment_subprocess_bootstraps_standard_composition_root() -> None:
    assert "from zinfra.di.bootstrap import get_container" in m._PREPARE_SEGMENT_SUBPROCESS_CODE
    assert "from zinfra.di.service_bootstrap import bootstrap_services" in m._PREPARE_SEGMENT_SUBPROCESS_CODE
    assert "bootstrap_services(get_container())" in m._PREPARE_SEGMENT_SUBPROCESS_CODE


def test_run_raw_intent_vs_formal_long_window_compare_uses_two_round_research_chain(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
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
                root / "2026-03-03" / "trading_plan_final.json",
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
                root / "2026-03-04" / "trading_plan_final.json",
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
            "--initial-cash",
            "100000",
            "--prepare-segment-execution-mode",
            "inprocess",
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
    assert all(_as_int(call["horizon"]) == 2 for call in paper_calls)
    assert all(str(call.get("initial_account_snapshot_path") or "").endswith("sandbox/round2/accounting/account_snapshot_history/2026-03-03_account_snapshot.json") for call in compare_calls)
    assert all(_as_int(call.get("market_data_min_bars")) == 2 for call in compare_calls)

    out_path = tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json"
    assert out_path.exists()
    payload = json.loads(out_path.read_text(encoding="utf-8"))
    assert payload["inputs"]["compare_mode"] == "snapshot_aligned"
    assert payload["compare"]["headline"] == "RAW 长窗收益高于 formal"
    assert payload["compare"]["total_return_delta_raw_minus_formal"] == pytest.approx(0.02)
    blockers = payload["diagnostics"]["formal_generation_blockers"]
    assert blockers["global_risk_blocked_days_count"] == 1
    assert blockers["no_signals_days_count"] == 1
    assert blockers["permission_mode_counts"] == {"capped_reentry": 1, "sell_only": 1}
    assert payload["diagnostics"]["round2_snapshot_build_monitor"]["missing_snapshot_days_count"] == 0
    assert payload["diagnostics"]["snapshot_aligned_window"]["segment_days_expected"] == 1
    assert payload["diagnostics"]["snapshot_aligned_window"]["segment_days_evaluated"] == 1
    pairs = payload["diagnostics"]["snapshot_aligned_pairs"]
    assert pairs["compared_days"] == 1
    assert pairs["raw_better_days"] == 1
    assert pairs["formal_better_days"] == 0
    assert pairs["sample"][0]["plan_day"] == "2026-03-03"
    assert payload["formal"]["metrics"]["final_value"] == pytest.approx(103000.0)
    assert payload["raw"]["metrics"]["final_value"] == pytest.approx(105000.0)
    assert payload["compare_plan_roots"]["initial_account_snapshot_path"] == ""


def test_run_raw_intent_vs_formal_long_window_compare_forwards_research_trading_policy_override(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    override_path = tmp_path / "policy_override.json"
    _write_json(
        override_path,
        {
            "policy_version": "research_override_demo",
            "schema_version": 1,
            "risk_profiles": {"normal": {"target_cash_ratio": 0.1}},
        },
    )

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
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)
    monkeypatch.setattr(
        m,
        "generate_paper_trading_last_report",
        lambda **_kwargs: {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.01,
                    "final_value": 101000.0,
                    "max_drawdown": -0.01,
                    "sharpe_ratio": 1.0,
                    "trade_count": 1,
                },
                "execution_diagnostics": {
                    "cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5},
                    "plan_coverage": {
                        "plan_coverage_ratio": 1.0,
                        "window_start": "2026-03-03",
                        "window_end": "2026-03-04",
                    },
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 99000.0, "portfolio_value": 101000.0, "positions": {}},
                ],
                "order_history": [],
            },
        },
    )
    def _fake_build_account_snapshots(**kwargs: object) -> dict[str, object]:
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
                "cash": 99000.0,
                "current_portfolio_value": 101000.0,
                "positions": {},
            },
        )
        return {"status": "ok"}

    def _fake_build_raw_sandbox(**kwargs: object) -> dict[str, object]:
        sandbox_plan_root = Path(str(kwargs["sandbox_plan_root"]))
        formal_resolved_plan_root = Path(str(kwargs["formal_resolved_plan_root"]))
        _write_json(
            sandbox_plan_root / "2026-03-03" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.1}]},
        )
        _write_json(
            sandbox_plan_root / "2026-03-04" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
        )
        _write_json(
            formal_resolved_plan_root / "2026-03-03" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.1}]},
        )
        _write_json(
            formal_resolved_plan_root / "2026-03-04" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
        )
        return {"status": "ok", "counts": {"written": 2}}

    monkeypatch.setattr(m, "build_isolated_account_snapshots_from_portfolio_history", _fake_build_account_snapshots)
    monkeypatch.setattr(m, "build_raw_trader_plan_sandbox", _fake_build_raw_sandbox)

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
            "--prepare-segment-execution-mode",
            "inprocess",
            "--trading-policy-override-path",
            str(override_path),
        ],
    )

    rc = m.main()

    assert rc == 0
    assert len(replay_calls) == 2
    assert all(str(call.get("trading_policy_override_path") or "") == str(override_path) for call in replay_calls)
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["compare_fingerprint"]


def test_run_raw_intent_vs_formal_long_window_compare_resume_compare_only_reuses_existing_artifacts(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
    _seed_existing_bootstrap_artifacts(tmp_path=tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    round1_root = tmp_path / "sandbox" / "round1" / "generated_plans" / "fp1"
    round2_root = tmp_path / "sandbox" / "round2" / "generated_plans" / "fp2"
    round2_snapshot_root = tmp_path / "sandbox" / "round2" / "accounting" / "account_snapshot_history"
    for root in (round1_root, round2_root):
        _write_json(root / "2026-03-03" / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
        _write_json(
            root / "2026-03-04" / "trading_plan_final.json",
            {
                "trading_plan": {"status": "ok"},
                "diagnostics": {
                    "reason": "ok",
                    "team_seat_budget": {
                        "evidence_source_summary": {
                            "risk_hard_limits": {
                                "status": "risk_ok",
                                "global_risk_blocked": False,
                                "permission_mode": "normal",
                            }
                        },
                        "change_reason_summary": {"top_constraint_reasons": []},
                    },
                },
            },
        )
    _write_json(
        tmp_path / "sandbox" / "round1" / "paper_trading_last.json",
        {
            "status": "ok",
            "result": {
                "metrics_basic": {
                    "total_return": 0.01,
                    "final_value": 101000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.0,
                    "trade_count": 3,
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 90000.0, "portfolio_value": 101000.0, "positions": {"AAA": 100.0}},
                ],
                "order_history": [],
            },
        },
    )
    _write_json(
        round2_snapshot_root / "2026-03-03_account_snapshot.json",
        {"as_of_date": "2026-03-03", "cash": 100000.0, "current_portfolio_value": 100000.0, "positions": {}},
    )
    _write_json(
        round2_snapshot_root / "2026-03-04_account_snapshot.json",
        {
            "as_of_date": "2026-03-04",
            "cash": 90000.0,
            "current_portfolio_value": 101000.0,
            "positions": {"AAA": {"shares": 100.0}},
        },
    )

    monkeypatch.setattr(
        m,
        "_build_research_account_snapshots",
        lambda **_kwargs: pytest.fail("resume compare_only should not rebuild research accounts"),
    )
    monkeypatch.setattr(
        m,
        "generate_production_aligned_replay_report",
        lambda **_kwargs: pytest.fail("resume compare_only should not rerun prepare replay"),
    )
    monkeypatch.setattr(
        m,
        "build_isolated_account_snapshots_from_portfolio_history",
        lambda **_kwargs: pytest.fail("resume compare_only should not rebuild round2 snapshots"),
    )

    adapter_calls: list[dict[str, object]] = []

    def _fake_adapter(**kwargs):
        adapter_calls.append(dict(kwargs))
        formal_root = Path(str(kwargs.get("formal_resolved_plan_root") or ""))
        raw_root = Path(str(kwargs.get("sandbox_plan_root") or ""))
        for root in (formal_root, raw_root):
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.1}]})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.0}]})
        return {"status": "ok", "counts": {"written": 2}}

    monkeypatch.setattr(m, "build_raw_trader_plan_sandbox", _fake_adapter)

    paper_calls: list[dict[str, object]] = []

    def _fake_paper(**kwargs):
        paper_calls.append(dict(kwargs))
        plan_root = str(kwargs.get("plan_root") or "")
        if "compare/formal_resolved" in plan_root:
            return {
                "status": "ok",
                "window_end": "2026-03-04",
                "result": {
                    "metrics_basic": {
                        "total_return": 0.02,
                        "final_value": 102000.0,
                        "max_drawdown": -0.03,
                        "sharpe_ratio": 1.0,
                        "trade_count": 2,
                    },
                    "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5}},
                    "portfolio_history": [
                        {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                        {"date": "2026-03-04", "cash": 92000.0, "portfolio_value": 102000.0, "positions": {"AAA": 100.0}},
                    ],
                    "order_history": [],
                },
            }
        return {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.03,
                    "final_value": 103000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.1,
                    "trade_count": 3,
                },
                "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.6, "avg_cash_ratio": 0.4}},
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 91000.0, "portfolio_value": 103000.0, "positions": {"AAA": 120.0}},
                ],
                "order_history": [],
            },
        }

    monkeypatch.setattr(m, "generate_paper_trading_last_report", _fake_paper)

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
            "--initial-cash",
            "100000",
            "--prepare-segment-execution-mode",
            "inprocess",
            "--resume-mode",
            "compare_only",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert len(adapter_calls) == 1
    assert str(adapter_calls[0]["source_plan_root"]).endswith("sandbox/round2/generated_plans/fp2")
    assert len(paper_calls) == 2
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["resume_mode"] == "compare_only"
    assert payload["research_account_bootstrap"]["status"] == "reused"
    assert payload["round1"]["replay"]["status"] == "reused"
    assert payload["round2"]["replay"]["status"] == "reused"
    assert payload["round2"]["snapshot_build"]["status"] == "reused"
    assert payload["compare"]["headline"] == "RAW 长窗收益高于 formal"
    assert payload["diagnostics"]["resume_mode"] == "compare_only"


def test_run_raw_intent_vs_formal_long_window_compare_resume_requires_existing_frozen_incumbents(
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
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **_kwargs: pytest.fail("resume missing frozen incumbents should raise before auto repair"),
    )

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
            "--initial-cash",
            "100000",
            "--prepare-segment-execution-mode",
            "inprocess",
            "--resume-mode",
            "compare_only",
        ],
    )

    with pytest.raises(SystemExit, match="resume_requires_existing_frozen_current_incumbents:"):
        m.main()


def test_run_raw_intent_vs_formal_long_window_compare_can_reuse_frozen_raw_root(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    frozen_raw_root = tmp_path / "frozen_raw"
    _write_json(
        frozen_raw_root / "2026-03-03" / "trading_plan_final.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.15, "override_reason": "raw_trader_adapter_no_formal_downstream_constraints"}]},
    )
    _write_json(
        frozen_raw_root / "2026-03-04" / "trading_plan_final.json",
        {"signals": [{"symbol": "AAA", "target_position": 0.05, "override_reason": "raw_trader_adapter_no_formal_downstream_constraints"}]},
    )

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
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.2}]})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.0}]})
        return {
            "status": "prepare_only",
            "results": {
                "effective_plan_root": str(root).replace("\\", "/"),
            },
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)

    def _fake_paper(**kwargs):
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
                        "cash_utilization": {"avg_invested_ratio": 0.60, "avg_cash_ratio": 0.40},
                        "plan_coverage": {"plan_coverage_ratio": 1.0, "window_start": "2026-03-03", "window_end": "2026-03-04"},
                    },
                    "portfolio_history": [
                        {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                        {"date": "2026-03-04", "cash": 90000.0, "portfolio_value": 101000.0, "positions": {"AAA": 100.0}},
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
                        "cash_utilization": {"avg_invested_ratio": 0.72, "avg_cash_ratio": 0.28},
                        "plan_coverage": {"plan_coverage_ratio": 1.0, "window_start": "2026-03-03", "window_end": "2026-03-04"},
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
                    "total_return": 0.02,
                    "final_value": 102000.0,
                    "max_drawdown": -0.03,
                    "sharpe_ratio": 0.9,
                    "trade_count": 4,
                },
                "execution_diagnostics": {
                    "cash_utilization": {"avg_invested_ratio": 0.68, "avg_cash_ratio": 0.32},
                    "plan_coverage": {"plan_coverage_ratio": 1.0, "window_start": "2026-03-03", "window_end": "2026-03-04"},
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                    {"date": "2026-03-04", "positions": {}, "cash": 93000.0, "portfolio_value": 102000.0},
                ],
            },
        }

    monkeypatch.setattr(m, "generate_paper_trading_last_report", _fake_paper)
    monkeypatch.setattr(
        m,
        "build_isolated_account_snapshots_from_portfolio_history",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": str(kwargs.get("snapshot_root") or ""),
            "snapshot_count": 2,
        },
    )
    monkeypatch.setattr(
        m,
        "build_raw_trader_plan_sandbox",
        lambda **_kwargs: pytest.fail("frozen raw root mode should not rebuild raw adapter"),
    )

    formal_copy_calls: list[dict[str, object]] = []

    def _fake_formal_copy(**kwargs):
        formal_copy_calls.append(dict(kwargs))
        formal_root = Path(str(kwargs.get("formal_resolved_plan_root") or ""))
        _write_json(formal_root / "2026-03-03" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.2}]})
        _write_json(formal_root / "2026-03-04" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.0}]})
        return {"status": "ok", "counts": {"formal_resolved_written": 2}}

    monkeypatch.setattr(m, "build_formal_resolved_plan_sandbox", _fake_formal_copy)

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
            "--prepare-segment-execution-mode",
            "inprocess",
            "--frozen-raw-root",
            str(frozen_raw_root),
        ],
    )

    rc = m.main()

    assert rc == 0
    assert formal_copy_calls
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["frozen_raw_root"] == str(frozen_raw_root).replace("\\", "/")
    assert payload["compare_plan_roots"]["raw_root"] == str(frozen_raw_root).replace("\\", "/")
    assert payload["compare_plan_roots"]["raw_root_source"] == "external_frozen_raw_root"
    assert payload["compare_plan_roots"]["raw_root_validation"]["status"] == "ok"


def test_run_raw_intent_vs_formal_long_window_compare_bootstraps_frozen_incumbent_overrides(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    incumbents_source = tmp_path / "seed_segment.json"
    _write_json(
        incumbents_source,
        {
            "results": {
                "current_incumbents_snapshot": {
                    "generated_at": "2026-03-02T12:00:00+00:00",
                    "stock_selector": {
                        "status": "ok",
                        "version_id": "selector_demo",
                        "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
                        "manifest_exists": True,
                        "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
                    },
                    "rl_incumbents": {
                        "status": "ok",
                        "updated_at_utc": "2026-03-02T12:00:00+00:00",
                        "by_trader": {
                            "stable": {
                                "status": "ok",
                                "artifact_id": "stable_rl_demo",
                                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                                "manifest_exists": True,
                                "updated_at_utc": "2026-03-02T12:00:00+00:00",
                                "as_of_date": "2026-03-02",
                            }
                        },
                    },
                }
            }
        },
    )
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")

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
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.2}]})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.0}]})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)
    monkeypatch.setattr(
        m,
        "generate_paper_trading_last_report",
        lambda **kwargs: {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.01 if "round1/" in str(kwargs.get("plan_root") or "") else 0.02,
                    "final_value": 101000.0 if "round1/" in str(kwargs.get("plan_root") or "") else 102000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.0,
                    "trade_count": 2,
                },
                "execution_diagnostics": {
                    "cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5},
                    "plan_coverage": {
                        "plan_coverage_ratio": 1.0,
                        "window_start": "2026-03-03",
                        "window_end": "2026-03-04",
                    },
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                    {"date": "2026-03-04", "positions": {"AAA": 100.0}, "cash": 92000.0, "portfolio_value": 102000.0},
                ],
                "order_history": [],
            },
        },
    )
    monkeypatch.setattr(
        m,
        "build_isolated_account_snapshots_from_portfolio_history",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": str(kwargs.get("snapshot_root") or ""),
            "snapshot_count": 2,
        },
    )
    monkeypatch.setattr(
        m,
        "build_raw_trader_plan_sandbox",
        lambda **kwargs: {
            "status": "ok",
            "sandbox_plan_root": str(kwargs.get("sandbox_plan_root") or ""),
            "formal_resolved_plan_root": str(kwargs.get("formal_resolved_plan_root") or ""),
            "counts": {"written": 2},
        },
    )
    monkeypatch.setattr(
        m,
        "_materialize_auto_bootstrap_current_incumbents_source",
        lambda **kwargs: pytest.fail("explicit bootstrap source should bypass auto materialize"),
    )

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
            "--prepare-segment-execution-mode",
            "inprocess",
            "--bootstrap-current-incumbents-source",
            str(incumbents_source),
        ],
    )

    rc = m.main()

    assert rc == 0
    assert len(replay_calls) == 2
    for call in replay_calls:
        assert str(call["current_incumbents_snapshot_override_path"]).endswith(
            "sandbox/_frozen_incumbents/current_incumbents_snapshot.json"
        )
        assert str(call["trader_rl_serving_registry_override_path"]).endswith(
            "sandbox/_frozen_incumbents/trader_rl_incumbent_registry.json"
        )
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    frozen = payload["compare_plan_roots"]["frozen_current_incumbents"]
    assert frozen["status"] == "ok"
    assert frozen["traders"] == ["stable"]
    assert payload["inputs"]["bootstrap_current_incumbents_source"] == str(incumbents_source).replace("\\", "/")
    assert payload["inputs"]["bootstrap_current_incumbents_mode"] == "explicit_source"


def test_run_raw_intent_vs_formal_long_window_compare_auto_bootstraps_current_incumbents_when_source_omitted(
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
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.2}]})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"signals": [{"symbol": "AAA", "target_position": 0.0}]})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)
    monkeypatch.setattr(
        m,
        "generate_paper_trading_last_report",
        lambda **kwargs: {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.01 if "round1/" in str(kwargs.get("plan_root") or "") else 0.02,
                    "final_value": 101000.0 if "round1/" in str(kwargs.get("plan_root") or "") else 102000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.0,
                    "trade_count": 2,
                },
                "execution_diagnostics": {
                    "cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5},
                    "plan_coverage": {
                        "plan_coverage_ratio": 1.0,
                        "window_start": "2026-03-03",
                        "window_end": "2026-03-04",
                    },
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "peak_portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 95000.0, "portfolio_value": 101000.0, "peak_portfolio_value": 101000.0, "positions": {"AAA": 100.0}},
                ],
                "order_history": [],
            },
        },
    )
    monkeypatch.setattr(
        m,
        "build_isolated_account_snapshots_from_portfolio_history",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": str(kwargs.get("snapshot_root") or ""),
            "snapshot_count": 2,
        },
    )
    monkeypatch.setattr(
        m,
        "build_raw_trader_plan_sandbox",
        lambda **kwargs: {
            "status": "ok",
            "sandbox_plan_root": str(kwargs.get("sandbox_plan_root") or ""),
            "formal_resolved_plan_root": str(kwargs.get("formal_resolved_plan_root") or ""),
            "counts": {"written": 2},
        },
    )

    auto_calls: list[dict[str, object]] = []

    def _fake_auto_bootstrap(**kwargs):
        auto_calls.append(dict(kwargs))
        source_path = Path("sandbox") / "_launcher" / "current_incumbents_source.json"
        _write_json(
            source_path,
            {
                "current_incumbents_snapshot": {
                    "generated_at": "2026-03-02T12:00:00+00:00",
                    "stock_selector": {
                        "status": "ok",
                        "version_id": "selector_demo",
                        "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
                        "manifest_exists": True,
                        "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
                    },
                    "rl_incumbents": {
                        "status": "ok",
                        "updated_at_utc": "2026-03-02T12:00:00+00:00",
                        "by_trader": {
                            "stable": {
                                "status": "ok",
                                "artifact_id": "stable_rl_demo",
                                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                                "manifest_exists": True,
                                "updated_at_utc": "2026-03-02T12:00:00+00:00",
                                "as_of_date": "2026-03-02",
                            }
                        },
                    },
                },
                "source_mode": "auto_live_snapshot_at_launch",
                "facts_only": True,
            },
        )
        return source_path

    monkeypatch.setattr(m, "_materialize_auto_bootstrap_current_incumbents_source", _fake_auto_bootstrap)
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")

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
            "--prepare-segment-execution-mode",
            "inprocess",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert auto_calls
    assert auto_calls[0]["sandbox_root"] == Path("sandbox")
    assert auto_calls[0]["trader_types"] == ["default", "stable", "trend", "opportunistic", "explorer"]
    for call in replay_calls:
        assert str(call["current_incumbents_snapshot_override_path"]).endswith(
            "sandbox/_frozen_incumbents/current_incumbents_snapshot.json"
        )
        assert str(call["trader_rl_serving_registry_override_path"]).endswith(
            "sandbox/_frozen_incumbents/trader_rl_incumbent_registry.json"
        )
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["bootstrap_current_incumbents_source"] == "sandbox/_launcher/current_incumbents_source.json"
    assert payload["inputs"]["bootstrap_current_incumbents_mode"] == "auto_live_snapshot_at_launch"
    assert payload["compare_plan_roots"]["frozen_current_incumbents"]["status"] == "ok"


def test_run_raw_intent_vs_formal_long_window_compare_keeps_explicit_four_traders_and_uses_non_default_owner(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    auto_calls: list[dict[str, object]] = []

    def _fake_auto_bootstrap(**kwargs):
        auto_calls.append(dict(kwargs))
        source_path = Path(str(kwargs.get("sandbox_root") or "sandbox")) / "_launcher" / "current_incumbents_source.json"
        _write_json(
            source_path,
            {
                "current_incumbents_snapshot": {
                    "generated_at": "2026-03-02T12:00:00+00:00",
                    "stock_selector": {
                        "status": "ok",
                        "version_id": "selector_demo",
                        "manifest_path": str((tmp_path / "selector_manifest.json").as_posix()),
                        "manifest_exists": True,
                        "model_paths": {"stable": str((tmp_path / "selector_model.bin").as_posix())},
                    },
                    "rl_incumbents": {
                        "status": "ok",
                        "updated_at_utc": "2026-03-02T12:00:00+00:00",
                        "by_trader": {
                            "stable": {
                                "status": "ok",
                                "artifact_id": "stable_rl_demo",
                                "manifest_path": str((tmp_path / "stable_rl_manifest.json").as_posix()),
                                "manifest_exists": True,
                                "updated_at_utc": "2026-03-02T12:00:00+00:00",
                                "as_of_date": "2026-03-02",
                            }
                        },
                    },
                },
                "source_mode": "auto_live_snapshot_at_launch",
                "facts_only": True,
            },
        )
        return source_path

    monkeypatch.setattr(m, "_materialize_auto_bootstrap_current_incumbents_source", _fake_auto_bootstrap)
    (tmp_path / "selector_manifest.json").write_text("{}", encoding="utf-8")
    (tmp_path / "selector_model.bin").write_text("demo", encoding="utf-8")
    (tmp_path / "stable_rl_manifest.json").write_text("{}", encoding="utf-8")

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
            _write_json(root / "2026-03-03" / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
            _write_json(root / "2026-03-04" / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)

    def _fake_paper(**kwargs):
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
                        "trade_count": 1,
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
                        },
                    ],
                    "order_history": [],
                },
            }
        return {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.02,
                    "final_value": 102000.0,
                    "max_drawdown": -0.01,
                    "sharpe_ratio": 1.0,
                    "trade_count": 1,
                },
                "execution_diagnostics": {
                    "cash_utilization": {
                        "avg_invested_ratio": 0.70,
                        "avg_cash_ratio": 0.30,
                    },
                    "plan_coverage": {
                        "plan_coverage_ratio": 1.0,
                        "window_start": "2026-03-03",
                        "window_end": "2026-03-04",
                    },
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                    {"date": "2026-03-04", "positions": {}, "cash": 98000.0, "portfolio_value": 102000.0},
                ],
            },
        }

    monkeypatch.setattr(m, "generate_paper_trading_last_report", _fake_paper)

    snapshot_build_calls: list[dict[str, object]] = []

    def _fake_snapshot_build(**kwargs):
        snapshot_build_calls.append(dict(kwargs))
        snapshot_root_out = Path(str(kwargs.get("snapshot_root") or ""))
        _write_json(
            snapshot_root_out / "2026-03-03_account_snapshot.json",
            {
                "as_of_date": "2026-03-03",
                "cash": 100000.0,
                "current_portfolio_value": 100000.0,
                "positions": {},
            },
        )
        return {
            "status": "ok",
            "snapshot_root": str(kwargs.get("snapshot_root") or ""),
            "snapshot_count": 1,
        }

    monkeypatch.setattr(m, "build_isolated_account_snapshots_from_portfolio_history", _fake_snapshot_build)
    monkeypatch.setattr(
        m,
        "build_raw_trader_plan_sandbox",
        lambda **kwargs: {
            "status": "ok",
            "sandbox_plan_root": str(kwargs.get("sandbox_plan_root") or ""),
            "formal_resolved_plan_root": str(kwargs.get("formal_resolved_plan_root") or ""),
            "counts": {"written": 2},
        },
    )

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
            "--trader-types",
            "stable,trend,opportunistic,explorer",
            "--prepare-segment-execution-mode",
            "inprocess",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert auto_calls
    assert auto_calls[0]["trader_types"] == ["stable", "trend", "opportunistic", "explorer"]
    assert replay_calls
    assert replay_calls[0]["trader_types"] == ["default", "stable", "trend", "opportunistic", "explorer"]
    assert replay_calls[-1]["trader_types"] == ["default", "stable", "trend", "opportunistic", "explorer"]
    assert snapshot_build_calls
    assert snapshot_build_calls[0]["owner_trader"] == "stable"
    assert snapshot_build_calls[0]["cash_allocation_mode"] == "formal_named_seed_from_cash_v1"
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["trader_types"] == ["stable", "trend", "opportunistic", "explorer"]


def test_run_raw_intent_vs_formal_long_window_compare_single_seed_mode_keeps_legacy_diagnostics(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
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

    def _fake_replay(**kwargs):
        trace_id = str(kwargs.get("trace_id") or "")
        if trace_id.endswith("__round1"):
            root = tmp_path / "sandbox" / "round1" / "generated_plans" / "fp1"
        else:
            root = tmp_path / "sandbox" / "round2" / "generated_plans" / "fp2"
            _write_json(
                root / "2026-03-03" / "trading_plan_final.json",
                {"trading_plan": {"status": "ok"}, "diagnostics": {}},
            )
            _write_json(
                root / "2026-03-04" / "trading_plan_final.json",
                {"trading_plan": {"status": "ok"}, "diagnostics": {}},
            )
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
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
                        "cash_utilization": {"avg_invested_ratio": 0.60, "avg_cash_ratio": 0.40},
                        "plan_coverage": {
                            "plan_coverage_ratio": 1.0,
                            "window_start": "2026-03-03",
                            "window_end": "2026-03-04",
                        },
                    },
                    "portfolio_history": [
                        {"date": "2026-03-03", "positions": {}, "cash": 100000.0, "portfolio_value": 100000.0},
                        {"date": "2026-03-04", "positions": {"AAA": 100.0}, "cash": 90000.0, "portfolio_value": 101000.0},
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
                        "cash_utilization": {"avg_invested_ratio": 0.72, "avg_cash_ratio": 0.28},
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
                    "cash_utilization": {"avg_invested_ratio": 0.85, "avg_cash_ratio": 0.15},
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

    def _fake_snapshot_build(**kwargs):
        snapshot_root2 = Path(str(kwargs.get("snapshot_root") or ""))
        _write_json(
            snapshot_root2 / "2026-03-03_account_snapshot.json",
            {
                "as_of_date": "2026-03-03",
                "cash": 100000.0,
                "current_portfolio_value": 100000.0,
                "positions": {},
            },
        )
        _write_json(
            snapshot_root2 / "2026-03-04_account_snapshot.json",
            {
                "as_of_date": "2026-03-04",
                "cash": 90000.0,
                "current_portfolio_value": 101000.0,
                "positions": {"AAA": {"shares": 100.0}},
            },
        )
        return {"status": "ok", "snapshot_root": str(kwargs.get("snapshot_root") or ""), "snapshot_count": 2}

    monkeypatch.setattr(m, "build_isolated_account_snapshots_from_portfolio_history", _fake_snapshot_build)
    monkeypatch.setattr(
        m,
        "build_raw_trader_plan_sandbox",
        lambda **kwargs: {
            "status": "ok",
            "sandbox_plan_root": str(kwargs.get("sandbox_plan_root") or ""),
            "formal_resolved_plan_root": str(kwargs.get("formal_resolved_plan_root") or ""),
            "counts": {"written": 2},
        },
    )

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
            "--prepare-segment-execution-mode",
            "inprocess",
            "--compare-mode",
            "single_seed",
        ],
    )

    rc = m.main()

    assert rc == 0
    compare_calls = [call for call in paper_calls if "compare/" in str(call.get("plan_root") or "")]
    assert len(compare_calls) == 2
    assert all(
        str(call.get("initial_account_snapshot_path") or "").endswith(
            "sandbox/round2/accounting/account_snapshot_history/2026-03-03_account_snapshot.json"
        )
        for call in compare_calls
    )
    assert all(call.get("market_data_min_bars") is None for call in compare_calls)
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["compare_mode"] == "single_seed"
    assert payload["diagnostics"]["formal_account_update_monitor"]["days_with_orders"] == 0
    assert payload["diagnostics"]["formal_account_update_monitor"]["days_with_position_change"] == 1
    drift = payload["diagnostics"]["formal_vs_round2_snapshot_drift"]
    assert drift["checked_days"] == 2
    assert drift["missing_snapshot_days_count"] == 0
    assert drift["drift_day_count"] == 1
    assert drift["first_drift_day"] == "2026-03-04"
    assert drift["drift_issue_counts"] == {"cash_drift": 1, "value_drift": 1}


def test_snapshot_aligned_compare_reuses_quarter_chunk_cache(
    tmp_path: Path,
    monkeypatch,
) -> None:
    formal_root = tmp_path / "compare" / "formal_resolved"
    raw_root = tmp_path / "compare" / "raw_intent"
    snapshot_root = tmp_path / "round2" / "accounting" / "account_snapshot_history"
    cache_root = tmp_path / "compare" / "snapshot_aligned_chunks"
    formal_root.mkdir(parents=True, exist_ok=True)
    raw_root.mkdir(parents=True, exist_ok=True)
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-31", "2026-04-01", "2026-04-02"):
        _write_json(snapshot_root / f"{day}_account_snapshot.json", {"as_of_date": day, "cash": 100000.0})

    calls: list[tuple[str, str, str]] = []

    def _fake_build_segment(**kwargs):
        label = str(kwargs.get("label") or "")
        plan_day = str(kwargs.get("plan_day") or "")
        settle_day = str(kwargs.get("settle_day") or "")
        calls.append((label, plan_day, settle_day))
        ret = 0.01 if label == "raw" else 0.005
        return {
            "label": label,
            "plan_day": plan_day,
            "settle_day": settle_day,
            "status": "ok",
            "snapshot_path": str(kwargs.get("snapshot_path") or ""),
            "report_status": "ok",
            "report_window_end": settle_day,
            "report_reasons": [],
            "start_cash": 100000.0,
            "start_value": 100000.0,
            "end_cash": 100000.0,
            "end_value": 101000.0 if label == "raw" else 100500.0,
            "value_delta": 1000.0 if label == "raw" else 500.0,
            "segment_return": ret,
            "trade_count": 1,
            "order_count": 1,
            "avg_invested_ratio": 0.5,
            "avg_cash_ratio": 0.5,
            "start_positions": {},
            "end_positions": {},
        }

    monkeypatch.setattr(m, "_build_snapshot_aligned_segment", _fake_build_segment)

    trading_days = ["2026-03-31", "2026-04-01", "2026-04-02", "2026-04-03"]
    out1 = m._run_snapshot_aligned_compare(
        formal_resolved_root=formal_root,
        raw_root=raw_root,
        round2_snapshot_root=snapshot_root,
        trading_days=trading_days,
        initial_cash=100000.0,
        compare_cache_root=cache_root,
        segment_mode="quarter",
        segment_plan_day_limit=0,
    )

    assert out1["diagnostics"]["compare_execution"]["chunk_count"] == 2
    assert out1["diagnostics"]["compare_execution"]["chunk_cache_hits"] == 0
    assert out1["diagnostics"]["snapshot_aligned_window"]["segment_days_evaluated"] == 3
    assert len(calls) == 6

    out2 = m._run_snapshot_aligned_compare(
        formal_resolved_root=formal_root,
        raw_root=raw_root,
        round2_snapshot_root=snapshot_root,
        trading_days=trading_days,
        initial_cash=100000.0,
        compare_cache_root=cache_root,
        segment_mode="quarter",
        segment_plan_day_limit=0,
    )

    assert out2["diagnostics"]["compare_execution"]["chunk_count"] == 2
    assert out2["diagnostics"]["compare_execution"]["chunk_cache_hits"] == 2
    assert len(calls) == 6
    assert len(list(cache_root.glob("*.json"))) == 2


def test_build_compare_lock_path_is_stable_for_same_sandbox(tmp_path: Path) -> None:
    sandbox_root = tmp_path / "sandbox"
    left = m._build_compare_lock_path(sandbox_root=sandbox_root)
    right = m._build_compare_lock_path(sandbox_root=sandbox_root)

    assert left == right
    assert left.as_posix().startswith("runtime_data/locks/raw_intent_vs_formal_long_window_compare__sandbox__")


def test_build_compare_identity_keeps_fingerprint_inputs(tmp_path: Path) -> None:
    parser = m._build_arg_parser()
    args = parser.parse_args(
        [
            "--start-date",
            "2026-03-03",
            "--end-date",
            "2026-03-04",
            "--snapshot-root",
            str(tmp_path / "runtime_data" / "stock_selection_history"),
            "--sandbox-root",
            "sandbox",
            "--compare-mode",
            "snapshot_aligned",
            "--snapshot-aligned-segment-mode",
            "quarter",
            "--snapshot-aligned-segment-plan-days",
            "5",
            "--prepare-segment-mode",
            "fixed_days",
            "--prepare-segment-plan-days",
            "10",
            "--initial-cash",
            "123456.7",
            "--frozen-raw-root",
            "frozen/raw",
        ]
    )

    identity = m._build_compare_identity(
        args=args,
        snapshot_root=tmp_path / "runtime_data" / "stock_selection_history",
        trader_types=["default", "stable"],
        frozen_raw_root=Path("frozen/raw"),
        bootstrap_current_incumbents_source=Path("sandbox/_launcher/current_incumbents_source.json"),
        auto_bootstrap_current_incumbents=True,
    )

    assert identity == {
        "start_date": "2026-03-03",
        "end_date": "2026-03-04",
        "snapshot_root": (tmp_path / "runtime_data" / "stock_selection_history").as_posix(),
        "trader_types": ["default", "stable"],
        "compare_mode": "snapshot_aligned",
        "snapshot_aligned_segment_mode": "quarter",
        "snapshot_aligned_segment_plan_days": 5,
        "prepare_segment_mode": "fixed_days",
        "prepare_segment_plan_days": 10,
        "initial_cash": 123456.7,
        "research_account_mode": "team_equal_seat",
        "frozen_raw_root": "frozen/raw",
        "trading_policy_override_path": "",
        "bootstrap_current_incumbents_source": "sandbox/_launcher/current_incumbents_source.json",
        "bootstrap_current_incumbents_mode": "auto_live_snapshot_at_launch",
    }


def test_single_trader_equal_seat_requires_one_named_trader() -> None:
    assert m._resolve_research_account_owner(
        research_account_mode="single_trader_equal_seat",
        trader_types=["trend"],
    ) == "trend"
    assert m._resolve_research_account_owner(
        research_account_mode="team_equal_seat",
        trader_types=["stable", "trend"],
    ) == ""
    with pytest.raises(SystemExit, match="requires_exactly_one_non_default_trader"):
        m._resolve_research_account_owner(
            research_account_mode="single_trader_equal_seat",
            trader_types=["stable", "trend"],
        )


def test_single_owner_round1_paper_requires_matching_initial_snapshot(tmp_path: Path) -> None:
    account_root = tmp_path / "research_account"
    snapshot_path = account_root / "account_snapshot_history" / "2026-03-03_account_snapshot.json"
    _write_json(
        snapshot_path,
        {"as_of_date": "2026-03-03", "cash": 45000.0, "current_portfolio_value": 45000.0},
    )
    assert m._resolve_single_owner_round1_paper_snapshot_path(
        research_account_root=account_root.as_posix(),
        start_date="2026-03-03",
        single_owner_trader="trend",
    ) == snapshot_path.as_posix()
    assert m._resolve_single_owner_round1_paper_snapshot_path(
        research_account_root=account_root.as_posix(),
        start_date="2026-03-03",
        single_owner_trader="",
    ) is None
    m._ensure_single_owner_round1_paper_initial_value(
        paper_report={"result": {"portfolio_history": [{"portfolio_value": 45000.0}]}},
        expected_initial_cash=45000.0,
    )
    with pytest.raises(RuntimeError, match="initial_value_mismatch"):
        m._ensure_single_owner_round1_paper_initial_value(
            paper_report={"result": {"portfolio_history": [{"portfolio_value": 100000.0}]}},
            expected_initial_cash=45000.0,
        )


def test_build_busy_payload_keeps_runtime_status_contract(tmp_path: Path) -> None:
    parser = m._build_arg_parser()
    args = parser.parse_args(
        [
            "--start-date",
            "2026-03-03",
            "--end-date",
            "2026-03-04",
            "--snapshot-root",
            str(tmp_path / "runtime_data" / "stock_selection_history"),
            "--sandbox-root",
            "sandbox",
            "--request-source",
            "demo_request",
        ]
    )
    runtime_status_path = tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_runtime.json"
    _write_json(runtime_status_path, {"status": "running", "phase": "round2_prepare", "trace_id": "existing_trace"})

    payload = m._build_busy_payload(
        args=args,
        snapshot_root=tmp_path / "runtime_data" / "stock_selection_history",
        sandbox_root=tmp_path / "sandbox",
        trader_types=["default", "stable"],
        resume_mode="none",
        trace_id="trace_demo",
        compare_fingerprint="fp_demo",
        bootstrap_current_incumbents_source=Path("sandbox/_launcher/current_incumbents_source.json"),
        auto_bootstrap_current_incumbents=True,
        lock_path=Path("runtime_data/locks/demo.lock"),
        runtime_status_path=runtime_status_path,
    )

    assert payload["status"] == "busy"
    assert payload["reason"] == "sandbox_root_already_running"
    assert payload["inputs"]["sandbox_root"] == (tmp_path / "sandbox").as_posix()
    assert payload["inputs"]["request_source"] == "demo_request"
    assert payload["inputs"]["compare_fingerprint"] == "fp_demo"
    assert payload["inputs"]["bootstrap_current_incumbents_mode"] == "auto_live_snapshot_at_launch"
    assert payload["diagnostics"]["lock_path"] == "runtime_data/locks/demo.lock"
    assert payload["diagnostics"]["runtime_status_path"] == runtime_status_path.as_posix()
    assert payload["diagnostics"]["busy_runtime_state"]["trace_id"] == "existing_trace"
    assert payload["facts_only"] is True


def test_build_initial_runtime_state_keeps_runtime_contract(tmp_path: Path) -> None:
    parser = m._build_arg_parser()
    args = parser.parse_args(
        [
            "--start-date",
            "2026-03-03",
            "--end-date",
            "2026-03-04",
            "--snapshot-root",
            str(tmp_path / "runtime_data" / "stock_selection_history"),
            "--sandbox-root",
            "sandbox",
            "--prepare-segment-execution-mode",
            "subprocess",
            "--request-source",
            "demo_request",
        ]
    )

    state = m._build_initial_runtime_state(
        args=args,
        snapshot_root=tmp_path / "runtime_data" / "stock_selection_history",
        sandbox_root=tmp_path / "sandbox",
        resume_mode="none",
        trace_id="trace_demo",
        pid=123,
        lock_path=Path("runtime_data/locks/demo.lock"),
        compare_fingerprint="fp_demo",
        frozen_raw_root=None,
        bootstrap_current_incumbents_source=Path("sandbox/_launcher/current_incumbents_source.json"),
        auto_bootstrap_current_incumbents=True,
    )

    assert state["status"] == "running"
    assert state["phase"] == "initializing"
    assert state["trace_id"] == "trace_demo"
    assert state["pid"] == 123
    assert state["lock_path"] == "runtime_data/locks/demo.lock"
    assert state["sandbox_root"] == (tmp_path / "sandbox").as_posix()
    assert state["snapshot_root"] == (tmp_path / "runtime_data" / "stock_selection_history").as_posix()
    assert state["compare_fingerprint"] == "fp_demo"
    assert state["inputs"]["prepare_segment_execution_mode"] == "subprocess"
    assert state["inputs"]["bootstrap_current_incumbents_mode"] == "auto_live_snapshot_at_launch"
    assert state["facts_only"] is True


def test_build_result_inputs_keeps_output_contract(tmp_path: Path) -> None:
    parser = m._build_arg_parser()
    args = parser.parse_args(
        [
            "--start-date",
            "2026-03-03",
            "--end-date",
            "2026-03-04",
            "--snapshot-root",
            str(tmp_path / "runtime_data" / "stock_selection_history"),
            "--sandbox-root",
            "sandbox",
            "--compare-mode",
            "single_seed",
            "--prepare-segment-execution-mode",
            "inprocess",
            "--initial-cash",
            "100001",
            "--request-source",
            "demo_request",
        ]
    )

    inputs = m._build_result_inputs(
        args=args,
        snapshot_root=tmp_path / "runtime_data" / "stock_selection_history",
        sandbox_root=tmp_path / "sandbox",
        trader_types=["default", "stable"],
        compare_mode="single_seed",
        resume_mode="compare_only",
        compare_fingerprint="fp_demo",
        frozen_raw_root=Path("frozen/raw"),
        bootstrap_current_incumbents_source=Path("sandbox/_launcher/current_incumbents_source.json"),
        auto_bootstrap_current_incumbents=False,
    )

    assert inputs == {
        "start_date": "2026-03-03",
        "end_date": "2026-03-04",
        "snapshot_root": (tmp_path / "runtime_data" / "stock_selection_history").as_posix(),
        "sandbox_root": (tmp_path / "sandbox").as_posix(),
        "trader_types": ["default", "stable"],
        "compare_mode": "single_seed",
        "resume_mode": "compare_only",
        "snapshot_aligned_segment_mode": "quarter",
        "snapshot_aligned_segment_plan_days": 0,
        "prepare_segment_mode": "quarter",
        "prepare_segment_plan_days": 0,
        "prepare_segment_execution_mode": "inprocess",
        "initial_cash": 100001.0,
        "research_account_mode": "team_equal_seat",
        "request_source": "demo_request",
        "compare_fingerprint": "fp_demo",
        "frozen_raw_root": "frozen/raw",
        "bootstrap_current_incumbents_source": "sandbox/_launcher/current_incumbents_source.json",
        "bootstrap_current_incumbents_mode": "explicit_source",
    }


def test_build_window_summary_keeps_output_contract() -> None:
    out = m._build_window_summary(
        trading_days=["2026-03-03", "2026-03-04", "2026-03-05"],
        snapshot_days=["2026-03-02", "2026-03-03"],
    )

    assert out == {
        "calendar_trading_day_count": 3,
        "calendar_first_day": "2026-03-03",
        "calendar_last_day": "2026-03-05",
        "snapshot_day_count": 2,
        "snapshot_first_day": "2026-03-02",
        "snapshot_last_day": "2026-03-03",
    }


def test_build_compare_plan_roots_payload_keeps_output_contract() -> None:
    payload = m._build_compare_plan_roots_payload(
        formal_resolved_root=Path("sandbox/compare/formal_resolved"),
        raw_root=Path("sandbox/compare/raw_intent"),
        adapter_summary={"status": "ok", "counts": {"written": 2}},
        raw_root_source="rebuilt_from_current_round2_formal",
        raw_root_validation={"status": "not_applicable", "facts_only": True},
        frozen_current_incumbents={"status": "ok", "traders": ["stable"]},
        compare_result={"initial_account_snapshot_path": "sandbox/round2/accounting/2026-03-03.json"},
    )

    assert payload == {
        "formal_resolved_root": "sandbox/compare/formal_resolved",
        "raw_root": "sandbox/compare/raw_intent",
        "adapter_summary": {"status": "ok", "counts": {"written": 2}},
        "raw_root_source": "rebuilt_from_current_round2_formal",
        "raw_root_validation": {"status": "not_applicable", "facts_only": True},
        "frozen_current_incumbents": {"status": "ok", "traders": ["stable"]},
        "initial_account_snapshot_path": "sandbox/round2/accounting/2026-03-03.json",
    }


def test_build_result_diagnostics_payload_keeps_output_contract() -> None:
    payload = m._build_result_diagnostics_payload(
        resume_mode="continue_partial",
        formal_generation_blockers={"status": "ok"},
        round2_snapshot_build_monitor={"status": "warning", "missing": 1},
        lock_path=Path("runtime_data/locks/demo.lock"),
        runtime_status_path=Path("sandbox/raw_intent_vs_formal_long_window_compare_runtime.json"),
        compare_result={
            "diagnostics": {
                "snapshot_aligned_window": {"status": "ok"},
                "compare_execution": {"chunk_count": 2},
            }
        },
    )

    assert payload == {
        "resume_mode": "continue_partial",
        "formal_generation_blockers": {"status": "ok"},
        "round2_snapshot_build_monitor": {"status": "warning", "missing": 1},
        "lock_path": "runtime_data/locks/demo.lock",
        "runtime_status_path": "sandbox/raw_intent_vs_formal_long_window_compare_runtime.json",
        "snapshot_aligned_window": {"status": "ok"},
        "compare_execution": {"chunk_count": 2},
    }


def test_build_round_payloads_keep_output_contract() -> None:
    round1 = {"status": "prepare_only", "results": {"effective_plan_root": "round1/root"}}
    round1_paper = {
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
                "cash_utilization": {"avg_invested_ratio": 0.6, "avg_cash_ratio": 0.4},
                "plan_coverage": {
                    "plan_coverage_ratio": 1.0,
                    "window_start": "2026-03-03",
                    "window_end": "2026-03-04",
                },
            },
        },
    }

    out1 = m._build_round1_payload(
        round1=round1,
        round1_plan_root=Path("sandbox/round1/prepared_plans"),
        round1_paper=round1_paper,
        round1_paper_path=Path("sandbox/round1/paper_trading_last.json"),
    )
    out2 = m._build_round2_payload(
        round2_snapshot_build={"status": "ok", "snapshot_count": 2},
        round2={"status": "prepare_only"},
        round2_plan_root=Path("sandbox/round2/prepared_plans"),
    )

    assert out1["replay"] == round1
    assert out1["plan_root"] == "sandbox/round1/prepared_plans"
    assert out1["paper_payload_path"] == "sandbox/round1/paper_trading_last.json"
    assert out1["paper_metrics"]["total_return"] == 0.01
    assert out1["paper_metrics"]["avg_invested_ratio"] == 0.6
    assert out1["paper_metrics"]["plan_coverage_ratio"] == 1.0
    assert out2 == {
        "snapshot_build": {"status": "ok", "snapshot_count": 2},
        "replay": {"status": "prepare_only"},
        "plan_root": "sandbox/round2/prepared_plans",
    }


def test_build_compare_side_payload_keeps_report_fallback() -> None:
    ok = m._build_compare_side_payload(
        metrics={"total_return": 0.02},
        report={"status": "ok", "mode": "snapshot_aligned"},
    )
    fallback = m._build_compare_side_payload(metrics={"total_return": None}, report=None)

    assert ok == {
        "metrics": {"total_return": 0.02},
        "report": {"status": "ok", "mode": "snapshot_aligned"},
    }
    assert fallback == {
        "metrics": {"total_return": None},
        "report": {"status": "error"},
    }


def test_main_returns_busy_when_same_sandbox_is_already_running(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    _write_json(
        tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_runtime.json",
        {"status": "running", "phase": "round2_prepare", "trace_id": "existing_trace"},
    )
    monkeypatch.setattr(m, "try_acquire_process_lock", lambda **_kwargs: None)
    monkeypatch.setattr(
        m,
        "_build_research_account_snapshots",
        lambda **_kwargs: pytest.fail("busy should return before starting research chain"),
    )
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
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "busy"
    assert payload["reason"] == "sandbox_root_already_running"
    assert payload["diagnostics"]["runtime_status_path"] == "sandbox/raw_intent_vs_formal_long_window_compare_runtime.json"
    assert payload["diagnostics"]["busy_runtime_state"]["trace_id"] == "existing_trace"


def test_snapshot_aligned_segment_forwards_cached_plan_days(
    tmp_path: Path,
    monkeypatch,
) -> None:
    plan_root = tmp_path / "compare" / "formal_resolved"
    snapshot_path = tmp_path / "round2" / "accounting" / "account_snapshot_history" / "2026-03-03_account_snapshot.json"
    plan_root.mkdir(parents=True, exist_ok=True)
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(snapshot_path, {"as_of_date": "2026-03-03", "cash": 100000.0, "current_portfolio_value": 100000.0})

    captured: dict[str, object] = {}

    def _fake_paper(**kwargs):
        captured["available_plan_days"] = kwargs.get("available_plan_days")
        return {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {"trade_count": 1},
                "execution_diagnostics": {
                    "cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5},
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 101000.0, "portfolio_value": 101000.0, "positions": {}},
                ],
                "order_history": [],
            },
        }

    monkeypatch.setattr(m, "generate_paper_trading_last_report", _fake_paper)

    out = m._build_snapshot_aligned_segment(
        label="formal",
        plan_root=plan_root,
        snapshot_path=snapshot_path,
        plan_day="2026-03-03",
        settle_day="2026-03-04",
        available_plan_days=["2026-03-03", "2026-03-04"],
    )

    assert out["status"] == "ok"
    assert captured["available_plan_days"] == ["2026-03-03", "2026-03-04"]


def test_prepare_only_replay_segments_merge_multi_segment_outputs(
    tmp_path: Path,
    monkeypatch,
) -> None:
    calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs):
        calls.append(dict(kwargs))
        start_date = str(kwargs.get("start_date") or "")
        end_date = str(kwargs.get("end_date") or "")
        root = tmp_path / "segments" / f"{start_date}_{end_date}"
        for day in (start_date, end_date):
            _write_json(
                root / day / "trading_plan_final.json",
                {"trading_plan": {"status": "ok"}, "signals": [{"symbol": day, "target_position": 0.1}]},
            )
        return {
            "status": "prepare_only",
            "reason": "prepare_only_stop_after_plan_artifacts",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)

    out = m._run_prepare_only_replay_segments(
        stage_label="round1",
        sandbox_root=tmp_path / "sandbox",
        trading_days=["2026-03-31", "2026-04-01", "2026-04-02"],
        segment_mode="quarter",
        segment_plan_day_limit=0,
        replay_kwargs={
            "start_date": "2026-03-31",
            "end_date": "2026-04-02",
            "runtime_channel": "demo_channel",
            "request_source": "demo_request",
            "trace_id": "demo_trace",
        },
    )

    assert len(calls) == 2
    assert calls[0]["start_date"] == "2026-03-31"
    assert calls[0]["end_date"] == "2026-03-31"
    assert calls[1]["start_date"] == "2026-04-01"
    assert calls[1]["end_date"] == "2026-04-02"
    assert out["status"] == "prepare_only"
    merged_root = Path(str(out["results"]["effective_plan_root"]))
    assert (merged_root / "2026-03-31" / "trading_plan_final.json").exists()
    assert (merged_root / "2026-04-01" / "trading_plan_final.json").exists()
    assert (merged_root / "2026-04-02" / "trading_plan_final.json").exists()
    segments = ((out.get("results") or {}).get("prepare_segments") or {}).get("segments") or []
    assert len(segments) == 2


def test_prepare_only_replay_segments_reuses_existing_completed_segments(
    tmp_path: Path,
    monkeypatch,
) -> None:
    existing_root = (
        tmp_path
        / "sandbox"
        / "round2"
        / "segment_generated_plans"
        / "segment_001"
        / "existing_fp"
    )
    _write_json(
        existing_root / "2026-03-31" / "trading_plan_final.json",
        {"trading_plan": {"status": "ok"}},
    )
    _write_json(
        tmp_path / "sandbox" / "round2" / "prepare_segments" / "segment_001.json",
        {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(existing_root).replace("\\", "/")},
        },
    )

    calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs):
        calls.append(dict(kwargs))
        start_date = str(kwargs.get("start_date") or "")
        end_date = str(kwargs.get("end_date") or "")
        root = tmp_path / "segments" / f"{start_date}_{end_date}"
        for day in (start_date, end_date):
            _write_json(root / day / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "generate_production_aligned_replay_report", _fake_replay)

    out = m._run_prepare_only_replay_segments(
        stage_label="round2",
        sandbox_root=tmp_path / "sandbox",
        trading_days=["2026-03-31", "2026-04-01", "2026-04-02"],
        segment_mode="quarter",
        segment_plan_day_limit=0,
        segment_execution_mode="inprocess",
        reuse_existing_segments=True,
        replay_kwargs={
            "start_date": "2026-03-31",
            "end_date": "2026-04-02",
            "runtime_channel": "demo_channel",
            "request_source": "demo_request",
            "trace_id": "demo_trace",
        },
    )

    assert len(calls) == 1
    assert calls[0]["start_date"] == "2026-04-01"
    segments = ((out.get("results") or {}).get("prepare_segments") or {}).get("segments") or []
    assert segments[0]["reused_existing_segment"] is True
    assert segments[0]["execution_mode"] == "reused"
    merged_root = Path(str(out["results"]["effective_plan_root"]))
    assert (merged_root / "2026-03-31" / "trading_plan_final.json").exists()
    assert (merged_root / "2026-04-01" / "trading_plan_final.json").exists()
    assert (merged_root / "2026-04-02" / "trading_plan_final.json").exists()


def test_prepare_only_replay_segments_can_dispatch_segments_via_subprocess_helper(
    tmp_path: Path,
    monkeypatch,
) -> None:
    calls: list[dict[str, object]] = []

    def _fake_subprocess_helper(**kwargs):
        calls.append(dict(kwargs))
        segment_index = int(kwargs["segment_index"])
        segment_kwargs = dict(kwargs["segment_kwargs"])
        root = tmp_path / "subproc_segments" / f"seg_{segment_index:03d}"
        start_date = str(segment_kwargs.get("start_date") or "")
        end_date = str(segment_kwargs.get("end_date") or "")
        for day in (start_date, end_date):
            _write_json(root / day / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
        return {
            "status": "prepare_only",
            "results": {"effective_plan_root": str(root).replace("\\", "/")},
        }

    monkeypatch.setattr(m, "_run_prepare_segment_subprocess", _fake_subprocess_helper)

    out = m._run_prepare_only_replay_segments(
        stage_label="round1",
        sandbox_root=tmp_path / "sandbox",
        trading_days=["2026-03-31", "2026-04-01", "2026-04-02"],
        segment_mode="quarter",
        segment_plan_day_limit=0,
        segment_execution_mode="subprocess",
        replay_kwargs={
            "start_date": "2026-03-31",
            "end_date": "2026-04-02",
            "runtime_channel": "demo_channel",
            "request_source": "demo_request",
            "trace_id": "demo_trace",
        },
    )

    assert len(calls) == 2
    assert calls[0]["segment_index"] == 1
    assert calls[1]["segment_index"] == 2
    segments = ((out.get("results") or {}).get("prepare_segments") or {}).get("segments") or []
    assert segments[0]["execution_mode"] == "subprocess"
    assert segments[1]["execution_mode"] == "subprocess"


def test_run_raw_intent_vs_formal_long_window_compare_continue_partial_reuses_prior_stages_and_resumes_round2(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _install_auto_bootstrap_current_incumbents_source(monkeypatch, tmp_path=tmp_path)
    _seed_existing_bootstrap_artifacts(tmp_path=tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    for day in ("2026-03-03", "2026-03-04"):
        (snapshot_root / f"{day}_stock_selection_by_trader.json").write_text("{}", encoding="utf-8")

    compare_identity = {
        "start_date": "2026-03-03",
        "end_date": "2026-03-04",
        "snapshot_root": snapshot_root.as_posix(),
        "trader_types": ["default", "stable", "trend", "opportunistic", "explorer"],
        "compare_mode": "snapshot_aligned",
        "snapshot_aligned_segment_mode": "quarter",
        "snapshot_aligned_segment_plan_days": 0,
        "prepare_segment_mode": "quarter",
        "prepare_segment_plan_days": 0,
        "initial_cash": 100000.0,
        "research_account_mode": "team_equal_seat",
        "frozen_raw_root": "",
        "trading_policy_override_path": "",
        "bootstrap_current_incumbents_source": "sandbox/_launcher/current_incumbents_source.json",
        "bootstrap_current_incumbents_mode": "auto_live_snapshot_at_launch",
    }
    fp_sha12 = m._sha1_12(compare_identity)
    research_root = tmp_path / "sandbox" / "_research_accounts" / f"cash_100000_{fp_sha12}"
    for day in ("2026-03-03", "2026-03-04"):
        _write_json(
            research_root / "account_snapshot_history" / f"{day}_account_snapshot.json",
            {"as_of_date": day, "cash": 100000.0, "current_portfolio_value": 100000.0, "positions": {}},
        )

    round1_root = tmp_path / "sandbox" / "round1" / "prepared_plans"
    for day in ("2026-03-03", "2026-03-04"):
        _write_json(round1_root / day / "trading_plan_final.json", {"trading_plan": {"status": "ok"}})
    _write_json(
        tmp_path / "sandbox" / "round1" / "paper_trading_last.json",
        {
            "status": "ok",
            "result": {
                "metrics_basic": {
                    "total_return": 0.01,
                    "final_value": 101000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.0,
                    "trade_count": 1,
                },
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 99000.0, "portfolio_value": 101000.0, "positions": {"AAA": 10.0}},
                ],
                "order_history": [],
            },
        },
    )
    _write_json(
        tmp_path / "sandbox" / "round2" / "accounting" / "account_snapshot_history" / "2026-03-03_account_snapshot.json",
        {"as_of_date": "2026-03-03", "cash": 100000.0, "current_portfolio_value": 100000.0, "positions": {}},
    )

    monkeypatch.setattr(
        m,
        "_build_research_account_snapshots",
        lambda **_kwargs: pytest.fail("continue_partial should reuse research accounts"),
    )
    monkeypatch.setattr(
        m,
        "generate_paper_trading_last_report",
        lambda **kwargs: {
            "status": "ok",
            "window_end": "2026-03-04",
            "result": {
                "metrics_basic": {
                    "total_return": 0.03 if "compare/formal_resolved" not in str(kwargs.get("plan_root") or "") else 0.02,
                    "final_value": 103000.0 if "compare/formal_resolved" not in str(kwargs.get("plan_root") or "") else 102000.0,
                    "max_drawdown": -0.02,
                    "sharpe_ratio": 1.0,
                    "trade_count": 2,
                },
                "execution_diagnostics": {"cash_utilization": {"avg_invested_ratio": 0.5, "avg_cash_ratio": 0.5}},
                "portfolio_history": [
                    {"date": "2026-03-03", "cash": 100000.0, "portfolio_value": 100000.0, "positions": {}},
                    {"date": "2026-03-04", "cash": 98000.0, "portfolio_value": 102000.0, "positions": {"AAA": 20.0}},
                ],
                "order_history": [],
            },
        },
    )
    monkeypatch.setattr(
        m,
        "build_isolated_account_snapshots_from_portfolio_history",
        lambda **_kwargs: pytest.fail("continue_partial should reuse round2 snapshots"),
    )

    round2_calls: list[dict[str, object]] = []

    def _fake_round2_prepare(**kwargs):
        round2_calls.append(dict(kwargs))
        root = tmp_path / "sandbox" / "round2" / "prepared_plans"
        for day in ("2026-03-03", "2026-03-04"):
            _write_json(
                root / day / "trading_plan_final.json",
                {
                    "trading_plan": {"status": "ok"},
                    "diagnostics": {
                        "reason": "ok",
                        "team_seat_budget": {
                            "evidence_source_summary": {
                                "risk_hard_limits": {
                                    "status": "risk_ok",
                                    "global_risk_blocked": False,
                                    "permission_mode": "normal",
                                }
                            },
                            "change_reason_summary": {"top_constraint_reasons": []},
                        },
                    },
                },
            )
        return {
            "status": "prepare_only",
            "results": {
                "effective_plan_root": str(root).replace("\\", "/"),
                "prepare_segments": {"segments": []},
            },
        }

    monkeypatch.setattr(m, "_run_prepare_only_replay_segments", _fake_round2_prepare)
    def _fake_build_raw_sandbox(**kwargs: object) -> dict[str, object]:
        sandbox_plan_root = Path(str(kwargs["sandbox_plan_root"]))
        formal_resolved_plan_root = Path(str(kwargs["formal_resolved_plan_root"]))
        _write_json(
            sandbox_plan_root / "2026-03-03" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.1}]},
        )
        _write_json(
            sandbox_plan_root / "2026-03-04" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
        )
        _write_json(
            formal_resolved_plan_root / "2026-03-03" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.08}]},
        )
        _write_json(
            formal_resolved_plan_root / "2026-03-04" / "trading_plan_final.json",
            {"signals": [{"symbol": "AAA", "target_position": 0.0}]},
        )
        return {"status": "ok", "counts": {"written": 2}}

    monkeypatch.setattr(m, "build_raw_trader_plan_sandbox", _fake_build_raw_sandbox)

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
            "--initial-cash",
            "100000",
            "--prepare-segment-execution-mode",
            "inprocess",
            "--resume-mode",
            "continue_partial",
        ],
    )

    rc = m.main()

    assert rc == 0
    assert len(round2_calls) >= 1
    assert round2_calls[-1]["stage_label"] == "round2"
    assert round2_calls[-1]["reuse_existing_segments"] is True
    payload = json.loads((tmp_path / "sandbox" / "raw_intent_vs_formal_long_window_compare_last.json").read_text(encoding="utf-8"))
    assert payload["inputs"]["resume_mode"] == "continue_partial"
    assert payload["research_account_bootstrap"]["status"] == "reused"
    assert payload["round2"]["snapshot_build"]["status"] == "reused"

