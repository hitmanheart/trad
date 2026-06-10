"""
文件路径：tests/unit/zservices/test_phaseB_team_seat_budget.py
文件名：test_phaseB_team_seat_budget.py
文件职责：保护 Phase B v1 的总账户聚合暴露事实层与团队席位预算快照，避免默认团队计划继续停留在“只看融合信号、不看总账户拥挤度”的旧口径。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd


class _FakeUnifiedDataManager:
    def get_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,
    ) -> pd.DataFrame:
        _ = (symbol, with_indicators)
        idx = pd.date_range(start=start_date, end=end_date, freq="D")
        close = pd.Series(range(1, len(idx) + 1), index=idx, dtype="float64")
        return pd.DataFrame(
            {
                "open": close,
                "high": close + 0.1,
                "low": close - 0.1,
                "close": close,
                "volume": 1_000_000.0,
            }
        )


class _FakeLocalExposureUDM:
    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:
        _ = date
        return pd.DataFrame(
            [
                {"con_code": "000001.SZ", "ts_code": "THS_A"},
                {"con_code": "000002.SZ", "ts_code": "THS_A"},
                {"con_code": "000003.SZ", "ts_code": "THS_B"},
                {"con_code": "000004.SZ", "ts_code": "THS_C"},
            ]
        )


class _FakeLocalExposureUDMWithLatestOnly:
    def load_sector_member(self, date: str | None = None) -> pd.DataFrame:
        if date is None:
            return pd.DataFrame([{"con_code": "000001.SZ", "ts_code": "THS_LATEST"}])
        return pd.DataFrame(columns=["con_code", "ts_code"])


def _formal_test_seats(*, total_cash: float, positions_by_seat: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:
    seats = ["stable", "trend", "opportunistic", "explorer"]
    per_seat_cash = float(total_cash) / float(len(seats))
    positions_by_seat = positions_by_seat if isinstance(positions_by_seat, dict) else {}
    return {
        seat: {
            "cash": float(per_seat_cash),
            "reserved_cash": 0.0,
            "deployable_cash": float(per_seat_cash),
            "positions": dict(positions_by_seat.get(seat) or {}),
        }
        for seat in seats
    }


def _prepare_stock_basic_snapshot(tmp_path: Path, *, as_of_yyyymmdd: str) -> Path:
    root = tmp_path / "trad_data" / "test_unified" / "raw" / "stock" / "basic"
    root.mkdir(parents=True, exist_ok=True)
    out = root / f"stock_basic_{as_of_yyyymmdd}.csv"
    pd.DataFrame(
        [
            {"ts_code": "000001.SZ", "industry": "银行"},
            {"ts_code": "000002.SZ", "industry": "银行"},
            {"ts_code": "000003.SZ", "industry": "科技"},
            {"ts_code": "000004.SZ", "industry": "消费"},
        ]
    ).to_csv(out, index=False)
    return out


def test_build_and_persist_team_account_exposure_snapshot(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.team_account_exposure_service import (
        TeamAccountExposurePaths,
        build_and_persist_team_account_exposure_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = accounting_dir / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {
                    "stable": {"positions": {"000001.SZ": {"shares_total": 100.0}}},
                    "trend": {"positions": {"000001.SZ": {"shares_total": 200.0}}},
                },
                "symbol_ownership": {
                    "000001.SZ": {
                        "stable": {"shares_total": 100.0},
                        "trend": {"shares_total": 200.0},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "total_value": 100000.0,
        "available_cash": 50000.0,
        "positions": {
            "000001.SZ": {"shares": 300.0},
            "000002.SZ": {"shares": 100.0},
        },
        "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
    }
    signals_list = [
        {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable", "supporting_traders": ["trend"]},
        {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend", "supporting_traders": []},
        {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic", "supporting_traders": []},
    ]

    out = build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-01-08",
        account_config=account_config,
        signals_list=signals_list,
        paths=TeamAccountExposurePaths(base_dir=runtime_dir),
    )

    assert out["exposure_version"] == "team_account_exposure_v1"
    assert out["same_symbol"]["multi_seat_symbol_count"] == 1
    assert out["same_symbol"]["shared_signal_symbol_count"] == 1
    assert out["industry_exposure"]["status"] == "ok"
    assert out["industry_exposure"]["crowded"] == ["银行"]
    assert out["theme_exposure"]["status"] == "ok"
    assert out["theme_exposure"]["crowded"] == ["THS_A"]
    assert Path(out["artifacts"]["last_path"]).exists()


def test_team_account_exposure_does_not_use_latest_theme_member_when_date_missing(
    tmp_path: Path, monkeypatch
) -> None:
    from zservices.trading.team_account_exposure_service import build_team_account_exposure_snapshot

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDMWithLatestOnly(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    out = build_team_account_exposure_snapshot(
        as_of_date="2026-01-08",
        account_config={
            "source": "test",
            "positions": {"000001.SZ": {"shares": 100.0}},
        },
        signals_list=[{"symbol": "000001.SZ", "owner_trader": "stable"}],
    )

    theme = out.get("theme_exposure") or {}
    source = theme.get("source") or {}
    assert theme.get("status") == "missing"
    assert theme.get("symbol_index") == {}
    assert source.get("reason") == "sector_member_snapshot_missing_for_date"


def test_team_account_exposure_defaults_to_sandbox_base_dir_for_research_ledger(
    tmp_path: Path, monkeypatch
) -> None:
    from zservices.trading.team_account_exposure_service import (
        build_and_persist_team_account_exposure_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    sandbox_root = tmp_path / "temp" / "compare_sandbox" / "_research_accounts" / "cash_200000_demo"
    seat_ledger_history = sandbox_root / "seat_ledger_history"
    seat_ledger_history.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = seat_ledger_history / "2026-01-08_seat_ledger.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {},
                "symbol_ownership": {},
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-01-08",
        account_config={
            "source": "research(compare_sandbox)",
            "positions": {},
            "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
        },
        signals_list=[],
    )

    assert Path(out["artifacts"]["last_path"]) == sandbox_root / "team_account_exposure_last.json"
    assert Path(out["artifacts"]["history_path"]) == sandbox_root / "team_account_exposure_history" / "2026-01-08_team_account_exposure.json"


def test_build_and_persist_team_seat_budget_snapshot_consumes_account_exposure(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = accounting_dir / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {
                    "stable": {
                        "cash": 20000.0,
                        "reserved_cash": 1000.0,
                        "deployable_cash": 19000.0,
                        "positions": {"000001.SZ": {"shares_total": 100.0}},
                    },
                    "trend": {
                        "cash": 18000.0,
                        "reserved_cash": 0.0,
                        "deployable_cash": 18000.0,
                        "positions": {"000002.SZ": {"shares_total": 100.0}},
                    },
                },
                "summary": {
                    "facts_only": True,
                    "owned_symbols": ["000001.SZ", "000002.SZ"],
                    "shared_symbols": ["000001.SZ"],
                    "legacy_unassigned_symbols": ["009999.SZ"],
                    "owner_assignment_method": "snapshot_position_rows_v1",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "total_value": 100000.0,
        "available_cash": 40000.0,
        "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
        "seat_ownership_summary": {
            "legacy_unassigned_symbols": ["009999.SZ"],
        },
    }
    signals_list = [
        {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable", "supporting_traders": ["trend"]},
        {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend", "supporting_traders": []},
    ]
    account_exposure = {
        "exposure_version": "team_account_exposure_v1",
        "same_symbol": {"multi_seat_symbols": ["000001.SZ"], "shared_signal_symbols": ["000001.SZ"]},
        "industry_exposure": {"crowded": ["银行"], "symbol_index": {"000001.SZ": ["银行"], "000002.SZ": ["银行"]}},
        "theme_exposure": {"crowded": ["THS_A"], "symbol_index": {"000001.SZ": ["THS_A"], "000002.SZ": ["THS_A"]}},
    }
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.1,
        max_orders_per_trader=3,
    )

    offline_eval_path = runtime_dir / "trading_plan_offline_eval_last.json"
    offline_eval_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-01-09T00:00:00Z",
                "window_end": "2026-01-08",
                "results": {
                    "stable__5": {"candidate": {"metrics": {"success": True, "total_return": 0.10, "max_drawdown": -0.03, "sharpe_ratio": 1.2, "trade_count": 3}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.06}}}},
                    "stable__20": {"candidate": {"metrics": {"success": True, "total_return": 0.20, "max_drawdown": -0.05, "sharpe_ratio": 1.5, "trade_count": 8}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.12}}}},
                    "trend__5": {"candidate": {"metrics": {"success": True, "total_return": 0.04, "max_drawdown": -0.02, "sharpe_ratio": 0.8, "trade_count": 2}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}}},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable", "trend"],
        signals_list=signals_list,
        account_config=account_config,
        cfg=cfg,
        account_exposure=account_exposure,
        paths=TeamSeatBudgetPaths(base_dir=runtime_dir),
    )

    constraints = out["seats"]["stable"]["constraints_applied"]
    assert "same_symbol_multi_seat_crowding" in constraints
    assert "industry_crowding" in constraints
    assert "theme_crowding" in constraints
    perf = out.get("performance_evidence") or {}
    stable_perf = (out.get("seats") or {}).get("stable", {}).get("performance_evidence") or {}
    assert perf.get("status") == "ok"
    assert perf.get("window_end") == "2026-01-08"
    assert stable_perf.get("available_horizons") == [5, 20]
    assert ((stable_perf.get("horizons") or {}).get("5") or {}).get("delta_vs_equal_weight") == 0.04
    evidence_src = out.get("evidence_source_summary") or {}
    change_summary = out.get("change_reason_summary") or {}
    assert ((evidence_src.get("seat_ledger") or {}).get("status")) == "ok"
    assert ((evidence_src.get("performance_evidence") or {}).get("status")) == "ok"
    assert change_summary.get("legacy_unassigned_present") is True
    assert ((change_summary.get("status_reason_counts") or {}).get("legacy_unassigned_present")) == 2
    assert Path(out["artifacts"]["last_path"]).exists()


def test_team_seat_budget_defaults_to_sandbox_base_dir_for_research_ledger(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        build_and_persist_team_seat_budget_snapshot,
    )

    sandbox_root = tmp_path / "temp" / "compare_sandbox" / "_research_accounts" / "cash_200000_demo"
    seat_ledger_history = sandbox_root / "seat_ledger_history"
    seat_ledger_history.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = seat_ledger_history / "2026-01-08_seat_ledger.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": {},
                "summary": {
                    "facts_only": True,
                    "legacy_unassigned_symbols": [],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable", "trend"],
        signals_list=[],
        account_config={
            "source": "research(compare_sandbox)",
            "total_value": 200000.0,
            "available_cash": 200000.0,
            "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
            "seat_ownership_summary": {"legacy_unassigned_symbols": []},
        },
        cfg=SimpleNamespace(
            target_gross_exposure=1.0,
            exposure_cap=0.9,
            max_position_size=0.1,
            max_orders_per_trader=3,
        ),
        risk_hard_limits={
            "status": "ok",
            "trade_permissions": {
                "allow_new_buy": True,
                "allow_reduce_sell": True,
                "allow_hold": True,
                "permission_mode": "normal",
            },
        },
        account_exposure={"status": "success", "exposure_version": "team_account_exposure_v1"},
        offline_eval_report_path=str((sandbox_root / "missing_offline_eval.json").as_posix()),
    )

    assert Path(out["artifacts"]["last_path"]) == sandbox_root / "team_seat_budget_last.json"
    assert Path(out["artifacts"]["history_path"]) == sandbox_root / "team_seat_budget_history" / "2026-01-08_team_seat_budget.json"


def test_build_and_persist_team_seat_budget_snapshot_keeps_reentry_mode_active(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    runtime_dir = tmp_path / "runtime_data"
    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable", "trend"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
        ],
        account_config={"total_value": 100000.0, "available_cash": 20000.0},
        cfg=SimpleNamespace(
            target_gross_exposure=1.0,
            exposure_cap=1.0,
            max_orders_per_trader=5,
            max_position_size=0.1,
        ),
        account_exposure={},
        risk_hard_limits={
            "status": "risk_capped",
            "effective_position_limit": 0.05,
            "trade_permissions": {
                "allow_new_buy": True,
                "allow_reduce_sell": True,
                "allow_hold": True,
                "permission_mode": "capped_reentry",
            },
        },
        paths=TeamSeatBudgetPaths(base_dir=runtime_dir),
    )

    evidence_src = out.get("evidence_source_summary") or {}
    risk_summary = evidence_src.get("risk_hard_limits") or {}
    assert risk_summary.get("status") == "risk_capped"
    assert risk_summary.get("global_risk_blocked") is False
    assert risk_summary.get("allow_new_buy") is True
    assert risk_summary.get("permission_mode") == "capped_reentry"


def test_build_and_persist_team_seat_budget_snapshot_marks_legacy_unassigned_from_ledger_even_without_symbols(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = accounting_dir / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-04-10",
                "status": "ok",
                "seats": {
                    "legacy_unassigned": {
                        "cash": 91686.33,
                        "reserved_cash": 0.0,
                        "deployable_cash": 91686.33,
                        "positions": {},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-04-10",
        trader_types=["stable"],
        signals_list=[],
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 100000.0,
            "available_cash": 91686.33,
            "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
            "seat_ownership_summary": {
                "legacy_unassigned_symbols": [],
            },
        },
        cfg=SimpleNamespace(
            target_gross_exposure=1.0,
            exposure_cap=0.9,
            max_position_size=0.1,
            max_orders_per_trader=3,
        ),
        paths=TeamSeatBudgetPaths(base_dir=runtime_dir),
    )

    change_summary = out.get("change_reason_summary") or {}
    assert change_summary.get("legacy_unassigned_present") is True


def test_default_plan_diagnostics_include_team_account_exposure_and_budget(tmp_path: Path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        m,
        "_try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "low", "confidence": 0.7},
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    seat_ledger_path = tmp_path / "runtime_data" / "accounting" / "seat_ledger_last.json"
    seat_ledger_path.parent.mkdir(parents=True, exist_ok=True)
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-01-08",
                "status": "ok",
                "seats": _formal_test_seats(
                    total_cash=50000.0,
                    positions_by_seat={
                        "stable": {
                            "000001.SZ": {"shares_total": 100.0},
                        },
                        "trend": {
                            "000002.SZ": {"shares_total": 100.0},
                        },
                    },
                ),
                "symbol_ownership": {},
                "summary": {
                    "facts_only": True,
                    "owned_symbols": [],
                    "shared_symbols": [],
                    "legacy_unassigned_symbols": [],
                    "owner_assignment_method": "snapshot_position_rows_v1",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    offline_eval_path = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    offline_eval_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-01-09T00:00:00Z",
                "window_end": "2026-01-08",
                "results": {
                    "stable__5": {"candidate": {"metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.03, "sharpe_ratio": 1.0, "trade_count": 2}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}}},
                    "trend__20": {"candidate": {"metrics": {"success": True, "total_return": 0.11, "max_drawdown": -0.04, "sharpe_ratio": 1.1, "trade_count": 5}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.09}}}},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        }
    }
    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "total_value": 100000.0,
        "available_cash": 60000.0,
        "positions": {
            "000001.SZ": {"shares": 100.0},
            "000002.SZ": {"shares": 100.0},
        },
        "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
        "seat_ownership_summary": {
            "owned_symbols": [],
            "shared_symbols": [],
            "legacy_unassigned_symbols": [],
            "owner_assignment_method": "snapshot_position_rows_v1",
        },
    }
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=account_config,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    payload = json.loads((out_dir / "trading_plan_default.json").read_text(encoding="utf-8"))
    diag = payload.get("diagnostics") or {}
    exposure = diag.get("team_account_exposure") or {}
    budget = diag.get("team_seat_budget") or {}
    assert exposure.get("exposure_version") == "team_account_exposure_v1"
    assert exposure.get("industry_exposure", {}).get("status") == "ok"
    assert exposure.get("theme_exposure", {}).get("status") == "ok"
    assert budget.get("budget_version") == "team_seat_budget_v1"
    assert budget.get("apply_mode_effective") == "preview"
    assert (budget.get("performance_evidence") or {}).get("window_end") == "2026-01-08"
    assert (((budget.get("seats") or {}).get("stable") or {}).get("performance_evidence") or {}).get("available_horizons") == [5]
    assert set((budget.get("seats") or {}).keys()) >= {"stable", "trend", "opportunistic", "explorer"}
    per_trader = diag.get("per_trader") if isinstance(diag.get("per_trader"), dict) else {}
    stable_feedback = ((per_trader.get("stable") or {}).get("team_seat_budget_feedback") if isinstance(per_trader.get("stable"), dict) else {}) or {}
    trend_feedback = ((per_trader.get("trend") or {}).get("team_seat_budget_feedback") if isinstance(per_trader.get("trend"), dict) else {}) or {}
    assert bool(stable_feedback.get("facts_only")) is True
    assert str(stable_feedback.get("seat_id") or "") == "stable"
    assert str(stable_feedback.get("budget_version") or "") == "team_seat_budget_v1"
    trader_evidence = payload.get("trader_evidence") if isinstance(payload.get("trader_evidence"), dict) else {}
    by_trader_feedback = trader_evidence.get("team_seat_budget_feedback_by_trader") if isinstance(trader_evidence.get("team_seat_budget_feedback_by_trader"), dict) else {}
    seat_state_snapshot_summary = trader_evidence.get("seat_state_snapshot_summary") if isinstance(trader_evidence.get("seat_state_snapshot_summary"), dict) else {}
    seat_state_snapshot_by_trader = trader_evidence.get("seat_state_snapshot_summary_by_trader") if isinstance(trader_evidence.get("seat_state_snapshot_summary_by_trader"), dict) else {}
    assert ((by_trader_feedback.get("stable") or {}).get("seat_id")) == "stable"
    assert seat_state_snapshot_summary.get("seat_count") == 4
    assert (seat_state_snapshot_summary.get("source_versions") or {}).get("budget_version") == "team_seat_budget_v1"
    assert ((seat_state_snapshot_by_trader.get("stable") or {}).get("seat_id")) == "stable"
    assert ((seat_state_snapshot_by_trader.get("stable") or {}).get("positions_summary") or {}).get("symbol_count") == 1
    assert ((by_trader_feedback.get("trend") or {}).get("status")) == str(trend_feedback.get("status") or "")
    assert str(stable_feedback.get("apply_mode_effective") or "") == "preview"
    assert isinstance(stable_feedback.get("constraints_applied"), list)
    assert ((stable_feedback.get("evidence_source_summary") or {}).get("account_exposure_status")) in {"ok", "success"}
    assert bool(trend_feedback.get("facts_only")) is True
    assert str(trend_feedback.get("seat_id") or "") == "trend"
    assert Path(str((exposure.get("artifacts") or {}).get("last_path") or "")).exists()
    assert Path(str((budget.get("artifacts") or {}).get("last_path") or "")).exists()
    plan_inputs_out = payload.get("plan_inputs") if isinstance(payload.get("plan_inputs"), dict) else {}
    seat_state_snapshot = ((((plan_inputs_out.get("default") or {}).get("portfolio_context") or {}).get("seat_state_snapshot")) if isinstance((plan_inputs_out.get("default") or {}).get("portfolio_context"), dict) else {}) or {}
    assert seat_state_snapshot.get("facts_only") is True
    assert seat_state_snapshot.get("read_only") is True
    assert seat_state_snapshot.get("as_of_date") == "2026-01-08"
    assert (seat_state_snapshot.get("source_versions") or {}).get("budget_version") == "team_seat_budget_v1"
    assert (seat_state_snapshot.get("source_versions") or {}).get("exposure_version") == "team_account_exposure_v1"
    assert Path(str((seat_state_snapshot.get("artifacts") or {}).get("seat_ledger_last_path") or "")).exists()
    stable_snapshot = ((seat_state_snapshot.get("seats") or {}).get("stable") if isinstance(seat_state_snapshot.get("seats"), dict) else {}) or {}
    assert stable_snapshot.get("owner_trader") == "stable"
    assert stable_snapshot.get("status") in {"active", "limited", "frozen"}
    assert isinstance(stable_snapshot.get("constraints_applied"), list)
    assert isinstance(stable_snapshot.get("positions_summary"), dict)
    assert "approved_buying_power" in stable_snapshot
    cv = diag.get("contract_validation") or {}
    assert cv.get("ok") is True
    assert cv.get("issues") == []


def test_window_end_plan_diagnostics_snapshot_includes_team_budget_and_exposure_summaries(tmp_path: Path) -> None:
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    plan_root = tmp_path / "plans"
    day_dir = plan_root / "2026-01-08"
    day_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "plan_metadata": {
            "as_of_date": "2026-01-08",
            "trader_type": "default",
            "generator_id": "unit-test",
        },
        "diagnostics": {
            "team_account_exposure": {
                "facts_only": True,
                "status": "success",
                "reason": "ok",
                "exposure_version": "team_account_exposure_v1",
                "same_symbol": {
                    "multi_seat_symbol_count": 2,
                    "multi_seat_symbols": ["000001.SZ", "000002.SZ"],
                    "shared_signal_symbol_count": 1,
                    "shared_signal_symbols": ["000001.SZ"],
                },
                "industry_exposure": {"status": "ok", "crowded": ["银行", "科技"]},
                "theme_exposure": {"status": "ok", "crowded": ["THS_A"]},
                "summary": {
                    "same_symbol_multi_seat_count": 2,
                    "same_symbol_shared_signal_count": 1,
                    "crowded_industry_count": 2,
                    "crowded_theme_count": 1,
                },
            },
            "team_seat_budget": {
                "facts_only": True,
                "status": "success",
                "reason": "ok",
                "budget_version": "team_seat_budget_v1",
                "mode": "equal_weight_hard_limits_v1",
                "apply_mode_effective": "preview",
                "performance_evidence": {
                    "status": "ok",
                    "window_end": "2026-01-08",
                    "by_trader": {
                        "stable": {"status": "ok", "available_horizons": [20, 60], "horizons": {"20": {"delta_vs_equal_weight": 0.03}, "60": {"delta_vs_equal_weight": 0.08}}},
                        "trend": {"status": "ok", "available_horizons": [20], "horizons": {"20": {"delta_vs_equal_weight": -0.01}}},
                        "explorer": {"status": "missing", "available_horizons": [], "horizons": {}},
                    },
                },
                "evidence_source_summary": {
                    "seat_ledger": {"status": "missing", "path": None, "seat_count": 0},
                    "account_exposure": {"status": "ok", "version": "team_account_exposure_v1"},
                    "performance_evidence": {"status": "ok", "window_end": "2026-01-08", "generated_at": None, "report_path": "runtime_data/trading_plan_offline_eval_last.json"},
                    "risk_hard_limits": {"status": "unknown", "global_risk_blocked": False},
                },
                "change_reason_summary": {
                    "frozen_seat_count": 1,
                    "limited_seat_count": 1,
                    "active_seat_count": 1,
                    "status_reason_counts": {
                        "industry_crowding": 1,
                        "same_symbol_multi_seat_crowding": 1,
                        "no_owned_signals_today": 1
                    },
                    "top_constraint_reasons": [
                        {"reason": "industry_crowding", "seat_count": 2},
                        {"reason": "no_owned_signals_today", "seat_count": 1},
                        {"reason": "same_symbol_multi_seat_crowding", "seat_count": 1}
                    ],
                    "legacy_unassigned_present": True,
                    "same_symbol_multi_seat_count": 2,
                    "crowded_industry_symbol_count": 3,
                    "crowded_theme_symbol_count": 1
                },
                "global_budget": {
                    "shared_symbol_count": 1,
                    "legacy_unassigned_symbol_count": 2,
                    "same_symbol_multi_seat_count": 2,
                    "crowded_industry_symbol_count": 3,
                    "crowded_theme_symbol_count": 1,
                },
                "seats": {
                    "stable": {
                        "status": "active",
                        "constraints_applied": ["industry_crowding"],
                        "performance_evidence": {"status": "ok", "available_horizons": [20, 60], "horizons": {"20": {"delta_vs_equal_weight": 0.03}, "60": {"delta_vs_equal_weight": 0.08}}},
                    },
                    "trend": {
                        "status": "limited",
                        "constraints_applied": ["same_symbol_multi_seat_crowding", "industry_crowding"],
                        "performance_evidence": {"status": "ok", "available_horizons": [20], "horizons": {"20": {"delta_vs_equal_weight": -0.01}}},
                    },
                    "explorer": {
                        "status": "frozen",
                        "constraints_applied": ["no_owned_signals_today"],
                        "performance_evidence": {"status": "missing", "available_horizons": [], "horizons": {}},
                    },
                },
            },
            "per_trader": {
                "stable": {
                    "team_seat_budget_feedback": {
                        "seat_id": "stable",
                        "status": "active",
                        "constraints_applied": ["industry_crowding"],
                        "deployable_cash": 19000.0,
                        "current_position_count": 1,
                        "performance_evidence_status": "ok",
                        "performance_available_horizons": [20, 60],
                        "evidence_source_summary": {
                            "seat_ledger_status": "missing",
                            "account_exposure_status": "ok",
                            "performance_evidence_status": "ok",
                            "risk_hard_limits_status": "unknown"
                        }
                    }
                },
                "trend": {
                    "team_seat_budget_feedback": {
                        "seat_id": "trend",
                        "status": "limited",
                        "constraints_applied": ["same_symbol_multi_seat_crowding", "industry_crowding"],
                        "deployable_cash": 8000.0,
                        "current_position_count": 1,
                        "performance_evidence_status": "ok",
                        "performance_available_horizons": [20],
                        "evidence_source_summary": {
                            "seat_ledger_status": "missing",
                            "account_exposure_status": "ok",
                            "performance_evidence_status": "ok",
                            "risk_hard_limits_status": "unknown"
                        }
                    }
                }
            },
        },
        "signals": [
            {"symbol": "000001.SZ", "target_position": 0.0, "signal_action": "sell", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "target_position": 0.03, "signal_action": "reduce", "owner_trader": "trend", "seat_id": "trend"},
        ],
        "trading_plan": {
            "orders": [
                {"symbol": "000001.SZ", "action": "sell", "owner_trader": "stable"},
                {"symbol": "000002.SZ", "action": "sell", "owner_trader": "trend"},
            ],
            "status": "ok",
        },
    }
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    out = svc._build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=date.fromisoformat("2026-01-08"),
        trader_types=["default"],
    )

    diag = (((out.get("by_trader") or {}).get("default") or {}).get("diagnostics") or {})
    exposure_summary = diag.get("team_account_exposure_summary") or {}
    budget_summary = diag.get("team_seat_budget_summary") or {}

    assert exposure_summary.get("same_symbol_multi_seat_count") == 2
    assert exposure_summary.get("crowded_industry_count") == 2
    assert exposure_summary.get("same_symbol_multi_seat_preview") == ["000001.SZ", "000002.SZ"]
    assert budget_summary.get("seat_count") == 3
    assert budget_summary.get("active_seat_count") == 1
    assert budget_summary.get("limited_seat_count") == 1
    assert budget_summary.get("frozen_seat_count") == 1
    assert budget_summary.get("performance_evidence_status") == "ok"
    assert budget_summary.get("performance_evidence_window_end") == "2026-01-08"
    assert budget_summary.get("performance_ready_seat_count") == 2
    assert budget_summary.get("performance_ready_seats_preview") == ["stable", "trend"]
    assert budget_summary.get("performance_horizons_covered") == [20, 60]
    assert budget_summary.get("positive_delta_20_seat_count") == 1
    assert budget_summary.get("positive_delta_60_seat_count") == 1
    change_reason_summary = budget_summary.get("change_reason_summary") or {}
    evidence_source_summary = budget_summary.get("evidence_source_summary") or {}
    assert ((change_reason_summary.get("status_reason_counts") or {}).get("industry_crowding")) == 1
    assert ((change_reason_summary.get("status_reason_counts") or {}).get("same_symbol_multi_seat_crowding")) == 1
    assert ((change_reason_summary.get("status_reason_counts") or {}).get("no_owned_signals_today")) == 1
    assert (evidence_source_summary.get("seat_ledger_status") or "") == "missing"
    assert (evidence_source_summary.get("account_exposure_status") or "") == "ok"
    assert (evidence_source_summary.get("performance_evidence_status") or "") == "ok"
    assert (evidence_source_summary.get("risk_hard_limits_status") or "") == "unknown"
    assert budget_summary.get("top_constraints") == [
        {"reason": "industry_crowding", "seat_count": 2},
        {"reason": "no_owned_signals_today", "seat_count": 1},
        {"reason": "same_symbol_multi_seat_crowding", "seat_count": 1},
    ]
    per_trader_feedback = diag.get("per_trader_team_seat_feedback_summary") or {}
    assert ((per_trader_feedback.get("stable") or {}).get("status")) == "active"
    assert ((per_trader_feedback.get("stable") or {}).get("performance_available_horizons")) == [20, 60]
    assert ((per_trader_feedback.get("trend") or {}).get("constraints_applied")) == ["same_symbol_multi_seat_crowding", "industry_crowding"]
    explicit_sell_summary = diag.get("explicit_sell_summary") or {}
    assert explicit_sell_summary.get("sell_signal_count") == 1
    assert explicit_sell_summary.get("sell_order_count") == 1
    assert explicit_sell_summary.get("missing_sell_order_count") == 0
    assert explicit_sell_summary.get("owner_traders_preview") == ["stable"]
    reduce_summary = diag.get("reduce_summary") or {}
    assert reduce_summary.get("reduce_signal_count") == 1
    assert reduce_summary.get("reduce_order_count") == 1
    assert reduce_summary.get("missing_reduce_order_count") == 0
    assert reduce_summary.get("owner_traders_preview") == ["trend"]


def test_default_plan_preseeds_named_seat_snapshot_before_team_build(tmp_path: Path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        m,
        "_try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "low", "confidence": 0.7},
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())

    seat_ledger_path = tmp_path / "runtime_data" / "accounting" / "seat_ledger_last.json"
    seat_ledger_path.parent.mkdir(parents=True, exist_ok=True)
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-04-17",
                "status": "ok",
                "seats": _formal_test_seats(total_cash=91741.71),
                "summary": {
                    "facts_only": True,
                    "owned_symbols": [],
                    "shared_symbols": [],
                    "legacy_unassigned_symbols": [],
                    "owner_assignment_method": "snapshot_position_rows_v1",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    captured: dict[str, Any] = {}

    def _fake_build_team_signals(self, snapshot, *, as_of_date, market_env_trader_suggestions=None, plan_inputs=None, account_config=None):
        _ = (self, snapshot, as_of_date, market_env_trader_suggestions, account_config)
        default_payload = plan_inputs.get("default") if isinstance(plan_inputs, dict) and isinstance(plan_inputs.get("default"), dict) else {}
        portfolio_context = default_payload.get("portfolio_context") if isinstance(default_payload.get("portfolio_context"), dict) else {}
        captured["seat_state_snapshot"] = portfolio_context.get("seat_state_snapshot")
        return {}, {"reason": "captured_no_team_signals"}

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-04-17",
        trader_types=None,
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 91741.71,
            "available_cash": 91741.71,
            "positions": {},
            "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
            "seat_ownership_summary": {
                "owned_symbols": [],
                "shared_symbols": [],
                "legacy_unassigned_symbols": [],
                "owner_assignment_method": "snapshot_position_rows_v1",
            },
        },
        output_dir=str(out_dir),
        plan_inputs={
            "default": {
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
                }
            }
        },
        config=cfg,
        prefer_governed_output=False,
    )

    seat_state_snapshot = captured.get("seat_state_snapshot") if isinstance(captured.get("seat_state_snapshot"), dict) else {}
    seats = seat_state_snapshot.get("seats") if isinstance(seat_state_snapshot.get("seats"), dict) else {}
    assert float(((seats.get("stable") or {}).get("approved_buying_power")) or 0.0) > 0.0
    assert float(((seats.get("trend") or {}).get("approved_buying_power")) or 0.0) > 0.0
    assert float(((seats.get("opportunistic") or {}).get("approved_buying_power")) or 0.0) > 0.0
    assert float(((seats.get("explorer") or {}).get("approved_buying_power")) or 0.0) > 0.0


def test_default_order_builder_uses_live_team_budget_snapshot(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    monkeypatch.setattr(m, "_get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(m, "_try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260417")

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    seat_ledger_path = accounting_dir / "seat_ledger_last.json"
    seat_ledger_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "as_of_date": "2026-04-17",
                "status": "ok",
                "seats": _formal_test_seats(total_cash=91741.71),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    captured: dict[str, Any] = {}

    def _fake_build_team_signals(
        self,
        snapshot,
        *,
        as_of_date,
        market_env_trader_suggestions=None,
        plan_inputs=None,
        account_config=None,
    ):
        _ = (self, snapshot, as_of_date, market_env_trader_suggestions, plan_inputs, account_config)
        return (
            {
                "000001.SZ": {"target_position": 0.04, "owner_trader": "stable", "seat_id": "stable"},
                "000002.SZ": {"target_position": 0.04, "owner_trader": "trend", "seat_id": "trend"},
                "000004.SZ": {"target_position": 0.04, "owner_trader": "explorer", "seat_id": "explorer"},
            },
            {
                "per_trader": {
                    "stable": {},
                    "trend": {},
                    "opportunistic": {},
                    "explorer": {},
                }
            },
        )

    def _fake_build_executable_orders_from_signals(
        *,
        as_of_date,
        cfg,
        portfolio,
        shares_by_symbol,
        signals,
        seat_state_snapshot=None,
        risk_hard_limits=None,
        enable_rebalance=False,
    ):
        _ = (as_of_date, cfg, portfolio, shares_by_symbol, signals, risk_hard_limits, enable_rebalance)
        captured["seat_state_snapshot"] = seat_state_snapshot
        return [], {"status": "captured", "summary": {"status": "success", "reason_code": "no_orders"}}

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)
    monkeypatch.setattr(m, "_build_executable_orders_from_signals", _fake_build_executable_orders_from_signals)

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
        candidate_ohlcv_lookback_days=30,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-04-17",
        trader_types=None,
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 91741.71,
            "available_cash": 91741.71,
            "positions": {},
            "seat_ledger": {"path": str(seat_ledger_path.as_posix())},
            "seat_ownership_summary": {
                "owned_symbols": [],
                "shared_symbols": [],
                "legacy_unassigned_symbols": [],
                "owner_assignment_method": "snapshot_position_rows_v1",
            },
        },
        output_dir=str(out_dir),
        plan_inputs={
            "default": {
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
                }
            }
        },
        config=cfg,
        prefer_governed_output=False,
    )

    seat_state_snapshot = captured.get("seat_state_snapshot") if isinstance(captured.get("seat_state_snapshot"), dict) else {}
    seats = seat_state_snapshot.get("seats") if isinstance(seat_state_snapshot.get("seats"), dict) else {}
    trend_row = (seats.get("trend") if isinstance(seats, dict) else {}) or {}
    explorer_row = (seats.get("explorer") if isinstance(seats, dict) else {}) or {}
    assert trend_row.get("status") == "active"
    assert "no_owned_signals_today" not in list(trend_row.get("constraints_applied") or [])
    assert float(trend_row.get("approved_buying_power") or 0.0) > 0.0
    assert explorer_row.get("status") == "active"


def test_team_seat_budget_shared_only_team_opportunity_keeps_new_risk_budget(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.1,
        max_orders_per_trader=3,
    )
    out = build_team_seat_budget_snapshot(
        as_of_date="2026-05-14",
        trader_types=["stable", "trend"],
        signals_list=[
            {
                "symbol": "000001.SZ",
                "owner_trader": "stable",
                "seat_id": "stable",
                "supporting_traders": ["trend"],
            }
        ],
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 100000.0,
            "available_cash": 100000.0,
        },
        cfg=cfg,
        account_exposure={},
    )

    seats = out.get("seats") if isinstance(out.get("seats"), dict) else {}
    trend_row = seats.get("trend") if isinstance(seats.get("trend"), dict) else {}

    assert trend_row.get("status") == "limited"
    assert "no_owned_signals_today" in list(trend_row.get("constraints_applied") or [])
    assert "shared_only_team_opportunity" in list(trend_row.get("constraints_applied") or [])
    assert float(trend_row.get("max_new_risk_this_cycle") or 0.0) > 0.0
