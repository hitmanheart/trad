"""
文件路径：tests/unit/zservices/test_phaseB_team_seat_budget.py
文件名：test_phaseB_team_seat_budget.py
文件职责：保护 Phase B v1 的总账户聚合暴露事实层与团队席位预算快照，避免默认团队计划继续停留在"只看融合信号、不看总账户拥挤度"的旧口径。
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pandas as pd
import pytest

from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zservices.trading.team_account_exposure_service import (
    build_and_persist_team_account_exposure_snapshot,
)
from zservices.trading.team_seat_budget_snapshot_service import (
    build_and_persist_team_seat_budget_snapshot,
)
from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path
from zservices.trading.trading_plan_offline_evaluation_service import (
    _build_window_end_plan_diagnostics_snapshot,
)


def _as_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _as_float(value: object, default: float = 0.0) -> float:
    if isinstance(value, (int, float, str)):
        return float(value)
    return default


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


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


def test_research_account_cannot_fall_back_to_formal_team_history_paths() -> None:
    research_account = {
        "source": "runtime_data/research/demo/account_snapshot_history/2026-01-08.json",
    }

    with pytest.raises(
        RuntimeError,
        match="research_account_requires_explicit_team_snapshot_root",
    ):
        build_and_persist_team_account_exposure_snapshot(
            as_of_date="2026-01-08",
            account_config=research_account,
            signals_list=[],
        )

    with pytest.raises(
        RuntimeError,
        match="research_account_requires_explicit_team_snapshot_root",
    ):
        build_and_persist_team_seat_budget_snapshot(
            as_of_date="2026-01-08",
            trader_types=["stable"],
            signals_list=[],
            account_config=research_account,
            cfg=SimpleNamespace(),
        )


def test_replay_account_uses_replay_local_team_snapshot_paths() -> None:
    from zservices.trading.team_account_exposure_service import (
        _resolve_paths_from_account_config as resolve_exposure_paths,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        _resolve_paths_from_account_config as resolve_budget_paths,
    )

    account_config = {
        "source": "ssot(/app/ai_trading/runtime/replay/runs/replay_case/accounts/A)",
        "research_only": True,
        "research_root": "/app/ai_trading/runtime/replay/runs/replay_case",
        "research_account_identity": {"lane_id": "A", "epoch_id": "replay_case"},
    }

    exposure_paths = resolve_exposure_paths(account_config)
    budget_paths = resolve_budget_paths(account_config)

    assert exposure_paths.base_dir == Path(
        "/app/ai_trading/runtime/replay/runs/replay_case/reports/team_account_exposure"
    )
    assert budget_paths.base_dir == Path(
        "/app/ai_trading/runtime/replay/runs/replay_case/reports/team_seat_budget"
    )
    assert "runtime_data" not in exposure_paths.last_path.parts
    assert "runtime_data" not in budget_paths.last_path.parts


def test_replay_account_persistence_cannot_write_formal_team_snapshot_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.team_account_exposure_service import (
        build_and_persist_team_account_exposure_snapshot,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        build_and_persist_team_seat_budget_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    account_root = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "case" / "accounts" / "A"
    account_config = {
        "source": f"ssot({account_root.as_posix()})",
        "research_only": True,
        "research_root": str(account_root.parent.parent),
        "research_account_identity": {"lane_id": "A", "epoch_id": "research_case"},
        "positions": {},
        "seats": {},
        "total_value": 200000.0,
        "available_cash": 200000.0,
    }
    exposure = build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-01-08", account_config=account_config, signals_list=[]
    )
    budget = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        signals_list=[],
        account_config=account_config,
        cfg=SimpleNamespace(target_gross_exposure=1.0, exposure_cap=0.9),
        account_exposure=exposure,
    )

    exposure_artifacts = _as_dict(exposure.get("artifacts"))
    budget_artifacts = _as_dict(budget.get("artifacts"))
    assert Path(str(exposure_artifacts.get("last_path"))).is_relative_to(
        tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "case" / "reports"
    )
    assert Path(str(budget_artifacts.get("last_path"))).is_relative_to(
        tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "case" / "reports"
    )
    assert not (tmp_path / "runtime_data" / "team_account_exposure_last.json").exists()
    assert not (tmp_path / "runtime_data" / "team_seat_budget_last.json").exists()


def test_research_root_alone_selects_isolated_team_snapshot_paths() -> None:
    from zservices.trading.team_account_exposure_service import (
        _resolve_paths_from_account_config as resolve_exposure_paths,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        _resolve_paths_from_account_config as resolve_budget_paths,
    )

    config = {"research_root": "/app/ai_trading/runtime/replay/runs/root_only"}

    exposure_paths = resolve_exposure_paths(config)
    budget_paths = resolve_budget_paths(config)

    assert exposure_paths.base_dir == Path(
        "/app/ai_trading/runtime/replay/runs/root_only/reports/team_account_exposure"
    )
    assert budget_paths.base_dir == Path(
        "/app/ai_trading/runtime/replay/runs/root_only/reports/team_seat_budget"
    )


def test_research_identity_cannot_use_formal_team_snapshot_paths() -> None:
    from zservices.trading.team_account_exposure_service import (
        build_and_persist_team_account_exposure_snapshot,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        build_and_persist_team_seat_budget_snapshot,
    )

    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "research_only": True,
        "research_root": "runtime_data",
        "research_account_identity": {"lane_id": "A", "epoch_id": "research_a_demo"},
    }
    with pytest.raises(
        RuntimeError,
        match="research_account_formal_team_account_exposure_path_forbidden",
    ):
        build_and_persist_team_account_exposure_snapshot(
            as_of_date="2026-01-08",
            account_config=account_config,
            signals_list=[],
        )
    with pytest.raises(
        RuntimeError,
        match="research_account_formal_team_seat_budget_path_forbidden",
    ):
        build_and_persist_team_seat_budget_snapshot(
            as_of_date="2026-01-08",
            trader_types=["stable"],
            signals_list=[],
            account_config=account_config,
            cfg=SimpleNamespace(),
        )


def test_research_account_cannot_use_explicit_formal_team_snapshot_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.team_account_exposure_service import (
        TeamAccountExposurePaths,
        build_and_persist_team_account_exposure_snapshot,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    formal_runtime = tmp_path / "runtime_data"
    research_account: dict[str, object] = {"source": "research(compare_sandbox)"}
    research_account.update(
        {
            "research_only": True,
            "research_root": str(tmp_path / "research"),
            "research_account_identity": {"lane_id": "A", "epoch_id": "compare_sandbox"},
        }
    )
    with pytest.raises(
        RuntimeError, match="research_account_requires_isolated_team_account_exposure_paths"
    ):
        build_and_persist_team_account_exposure_snapshot(
            as_of_date="2026-01-08",
            account_config=research_account,
            signals_list=[],
            paths=TeamAccountExposurePaths(base_dir=formal_runtime),
        )
    with pytest.raises(
        RuntimeError, match="research_account_requires_isolated_team_seat_budget_paths"
    ):
        build_and_persist_team_seat_budget_snapshot(
            as_of_date="2026-01-08",
            trader_types=["stable"],
            signals_list=[],
            account_config=research_account,
            cfg=SimpleNamespace(),
            paths=TeamSeatBudgetPaths(base_dir=formal_runtime),
        )


def test_research_account_root_uses_lane_local_team_snapshot_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading.team_account_exposure_service import (
        build_and_persist_team_account_exposure_snapshot,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        build_and_persist_team_seat_budget_snapshot,
    )

    monkeypatch.chdir(tmp_path)
    account_root = tmp_path / "ai_trading" / "runtime" / "accounts" / "A"
    account_config = {
        "source": f"ssot({account_root.as_posix()})",
        "research_only": True,
        "research_root": str(account_root),
        "research_account_identity": {"lane_id": "A", "epoch_id": "research_a_demo"},
        "total_value": 100000.0,
        "available_cash": 100000.0,
    }
    exposure = build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-01-08",
        account_config=account_config,
        signals_list=[],
    )
    budget = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        signals_list=[],
        account_config=account_config,
        cfg=SimpleNamespace(
            target_gross_exposure=1.0,
            exposure_cap=0.9,
            max_orders_per_trader=3,
            max_position_size=0.1,
        ),
    )

    exposure_path = str(_as_dict(exposure.get("artifacts")).get("last_path")).replace("\\", "/")
    budget_path = str(_as_dict(budget.get("artifacts")).get("last_path")).replace("\\", "/")
    assert exposure_path.endswith("/ai_trading/runtime/accounts/A/reports/team_account_exposure/team_account_exposure_last.json")
    assert budget_path.endswith("/ai_trading/runtime/accounts/A/reports/team_seat_budget/team_seat_budget_last.json")


def test_historical_and_compare_account_sources_are_isolated() -> None:
    from zservices.trading.team_account_exposure_service import (
        _resolve_paths_from_account_config as resolve_exposure_paths,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        _resolve_paths_from_account_config as resolve_budget_paths,
    )

    sources = [
        "ssot(runtime_data/accounting/account_snapshot_history)",
        "isolated_account_snapshot_root(/app/research/accounts/A/account_snapshot_history)",
    ]
    for source in sources:
        cfg = {
            "source": source,
            "research_only": True,
            "research_root": "/app/research/runs/compare_case",
            "research_account_identity": {"lane_id": "A", "epoch_id": "compare_case"},
        }
        exposure = resolve_exposure_paths(cfg)
        budget = resolve_budget_paths(cfg)
        assert "team_account_exposure_last.json" in exposure.last_path.as_posix()
        assert "team_seat_budget_last.json" in budget.last_path.as_posix()
        assert exposure.base_dir != Path("runtime_data")
        assert budget.base_dir != Path("runtime_data")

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


def test_build_and_persist_team_account_exposure_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "total_value": 100000.0,
        "available_cash": 50000.0,
        "positions": {
            "000001.SZ": {"shares": 300.0},
            "000002.SZ": {"shares": 100.0},
        },
        "seats": {
            "stable": {"cash": 25000.0, "positions": {"000001.SZ": {"shares_total": 100.0}}},
            "trend": {"cash": 25000.0, "positions": {"000001.SZ": {"shares_total": 200.0}}},
            "opportunistic": {"cash": 25000.0, "positions": {}},
            "explorer": {"cash": 25000.0, "positions": {}},
        },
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
    same_symbol = _as_dict(out["same_symbol"])
    industry_exposure = _as_dict(out["industry_exposure"])
    theme_exposure = _as_dict(out["theme_exposure"])
    artifacts = _as_dict(out["artifacts"])
    assert same_symbol["multi_seat_symbol_count"] == 1
    assert same_symbol["shared_signal_symbol_count"] == 1
    assert industry_exposure["status"] == "ok"
    assert industry_exposure["crowded"] == ["银行"]
    assert theme_exposure["status"] == "ok"
    assert theme_exposure["crowded"] == ["THS_A"]
    assert Path(str(artifacts["last_path"])).exists()


def test_team_account_exposure_last_pointer_does_not_move_backwards(tmp_path: Path) -> None:
    from zservices.trading.team_account_exposure_service import (
        TeamAccountExposurePaths,
        build_and_persist_team_account_exposure_snapshot,
    )

    paths = TeamAccountExposurePaths(base_dir=tmp_path / "runtime_data")
    paths.last_path.parent.mkdir(parents=True, exist_ok=True)
    paths.last_path.write_text(
        json.dumps({"as_of_date": "2026-09-04", "status": "success", "marker": "newer"}),
        encoding="utf-8",
    )

    build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-04-17",
        account_config={"source": "ssot(runtime_data/accounting)", "positions": {}, "seats": {}},
        signals_list=[],
        paths=paths,
    )

    latest = json.loads(paths.last_path.read_text(encoding="utf-8"))
    history = json.loads(
        paths.history_path(as_of_date="2026-04-17").read_text(encoding="utf-8")
    )
    assert latest["as_of_date"] == "2026-09-04"
    assert latest["marker"] == "newer"
    assert history["as_of_date"] == "2026-04-17"


def test_team_seat_budget_last_pointer_does_not_move_backwards(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    paths = TeamSeatBudgetPaths(base_dir=tmp_path / "runtime_data")
    paths.last_path.parent.mkdir(parents=True, exist_ok=True)
    paths.last_path.write_text(
        json.dumps({"as_of_date": "2026-09-04", "status": "success", "marker": "newer"}),
        encoding="utf-8",
    )

    build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-04-17",
        trader_types=[],
        signals_list=[],
        account_config={"source": "ssot(runtime_data/accounting)", "seats": {}},
        cfg=SimpleNamespace(),
        paths=paths,
    )

    latest = json.loads(paths.last_path.read_text(encoding="utf-8"))
    history = json.loads(
        paths.history_path(as_of_date="2026-04-17").read_text(encoding="utf-8")
    )
    assert latest["as_of_date"] == "2026-09-04"
    assert latest["marker"] == "newer"
    assert history["as_of_date"] == "2026-04-17"


def test_team_snapshot_last_pointer_rejects_invalid_candidate_date(tmp_path: Path) -> None:
    from zservices.trading.team_account_exposure_service import (
        _should_update_last as should_update_exposure,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        _should_update_last as should_update_budget,
    )

    last_path = tmp_path / "last.json"
    last_path.write_text(json.dumps({"as_of_date": "2026-09-04"}), encoding="utf-8")
    candidate = {"as_of_date": "not-a-date", "status": "success"}

    assert not should_update_exposure(last_path=last_path, candidate=candidate)
    assert not should_update_budget(last_path=last_path, candidate=candidate)


def test_team_snapshot_last_pointer_accepts_iso_and_compact_dates(tmp_path: Path) -> None:
    from zservices.trading.team_account_exposure_service import (
        _should_update_last as should_update_exposure,
    )
    from zservices.trading.team_seat_budget_snapshot_service import (
        _should_update_last as should_update_budget,
    )

    last_path = tmp_path / "last.json"
    for should_update in (should_update_exposure, should_update_budget):
        last_path.write_text(json.dumps({"as_of_date": "2026-09-04"}), encoding="utf-8")
        assert should_update(last_path=last_path, candidate={"as_of_date": "20260905"})

        last_path.write_text(json.dumps({"as_of_date": "20260905"}), encoding="utf-8")
        assert not should_update(last_path=last_path, candidate={"as_of_date": "2026-09-04"})

        last_path.write_text(json.dumps({"as_of_date": "20260905"}), encoding="utf-8")
        assert should_update(last_path=last_path, candidate={"as_of_date": "2026-09-05"})


def test_team_snapshot_writers_serialize_concurrent_dates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Concurrent workers must not let an older candidate replace a newer last pointer."""
    import zservices.trading.team_account_exposure_service as exposure_mod
    import zservices.trading.team_seat_budget_snapshot_service as budget_mod

    exposure_paths = exposure_mod.TeamAccountExposurePaths(base_dir=tmp_path / "exposure")
    budget_paths = budget_mod.TeamSeatBudgetPaths(base_dir=tmp_path / "budget")

    def _fake_exposure(*, as_of_date: str, **_: object) -> dict[str, object]:
        return {"as_of_date": as_of_date, "status": "ok"}

    def _fake_budget(*, as_of_date: str, **_: object) -> dict[str, object]:
        return {"as_of_date": as_of_date, "status": "ok"}

    monkeypatch.setattr(exposure_mod, "build_team_account_exposure_snapshot", _fake_exposure)
    monkeypatch.setattr(budget_mod, "build_team_seat_budget_snapshot", _fake_budget)

    dates = ["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"]
    with ThreadPoolExecutor(max_workers=len(dates) * 2) as pool:
        futures = [
            pool.submit(
                exposure_mod.build_and_persist_team_account_exposure_snapshot,
                as_of_date=day,
                account_config={"source": "ssot(runtime_data/accounting)"},
                signals_list=[],
                paths=exposure_paths,
            )
            for day in dates
        ]
        futures.extend(
            pool.submit(
                budget_mod.build_and_persist_team_seat_budget_snapshot,
                as_of_date=day,
                trader_types=[],
                signals_list=[],
                account_config={"source": "ssot(runtime_data/accounting)"},
                cfg=SimpleNamespace(),
                paths=budget_paths,
            )
            for day in dates
        )
        for future in futures:
            future.result()

    exposure_last = json.loads(exposure_paths.last_path.read_text(encoding="utf-8"))
    budget_last = json.loads(budget_paths.last_path.read_text(encoding="utf-8"))
    assert exposure_last["as_of_date"] == "2026-09-04"
    assert budget_last["as_of_date"] == "2026-09-04"
    for day in dates:
        assert exposure_paths.history_path(as_of_date=day).exists()
        assert budget_paths.history_path(as_of_date=day).exists()


def test_process_lock_reports_contention_and_releases(tmp_path: Path) -> None:
    from zinfra.utils.process_lock import try_acquire_process_lock

    lock_path = tmp_path / "snapshot.lock"
    first = try_acquire_process_lock(path=str(lock_path))
    assert first is not None
    try:
        assert try_acquire_process_lock(path=str(lock_path)) is None
    finally:
        first.release()
    second = try_acquire_process_lock(path=str(lock_path))
    assert second is not None
    second.release()


def test_team_account_exposure_does_not_use_latest_theme_member_when_date_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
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

    theme = _as_dict(out.get("theme_exposure"))
    source = _as_dict(theme.get("source"))
    assert theme.get("status") == "missing"
    assert theme.get("symbol_index") == {}
    assert source.get("reason") == "sector_member_snapshot_missing_for_date"


def test_team_account_exposure_defaults_to_sandbox_base_dir_for_research_ledger(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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

    sandbox_root = tmp_path / "temp" / "compare_sandbox" / "_research_accounts" / "cash_200000_demo"
    out = build_and_persist_team_account_exposure_snapshot(
        as_of_date="2026-01-08",
        account_config={
            "source": "research(compare_sandbox)",
            "positions": {},
            "account_snapshot": {"path": str((sandbox_root / "account_snapshot_history" / "2026-01-08_account_snapshot.json").as_posix())},
            "seats": {},
        },
        signals_list=[],
        paths=TeamAccountExposurePaths(base_dir=sandbox_root),
    )

    artifacts = _as_dict(out["artifacts"])
    assert Path(str(artifacts["last_path"])) == sandbox_root / "team_account_exposure_last.json"
    assert Path(str(artifacts["history_path"])) == sandbox_root / "team_account_exposure_history" / "2026-01-08_team_account_exposure.json"


def test_build_and_persist_team_seat_budget_snapshot_consumes_account_exposure(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    account_seats = {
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
    }

    account_config = {
        "source": "ssot(runtime_data/accounting)",
        "total_value": 100000.0,
        "available_cash": 40000.0,
        "account_snapshot": {"path": str((accounting_dir / "account_snapshot_last.json").as_posix())},
        "seats": account_seats,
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
                    "stable__25": {"candidate": {"metrics": {"success": True, "total_return": 0.10, "max_drawdown": -0.03, "sharpe_ratio": 1.2, "trade_count": 3}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.06}}}, "effective_25d_evidence": {"status": "ok", "days_with_valid_decision": 25, "valid_decision_ratio": 1.0}},
                    "stable__20": {"candidate": {"metrics": {"success": True, "total_return": 0.20, "max_drawdown": -0.05, "sharpe_ratio": 1.5, "trade_count": 8}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.12}}}},
                    "trend__25": {"candidate": {"metrics": {"success": True, "total_return": 0.04, "max_drawdown": -0.02, "sharpe_ratio": 0.8, "trade_count": 2}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}}, "effective_25d_evidence": {"status": "ok", "days_with_valid_decision": 25, "valid_decision_ratio": 1.0}},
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
        offline_eval_report_path=str(offline_eval_path.as_posix()),
    )

    seats = _as_dict(out["seats"])
    stable_seat = _as_dict(seats["stable"])
    constraints = _as_list(stable_seat["constraints_applied"])
    assert "same_symbol_multi_seat_crowding" in constraints
    assert "industry_crowding" in constraints
    assert "theme_crowding" in constraints
    perf = _as_dict(out.get("performance_evidence"))
    stable_perf = _as_dict(stable_seat.get("performance_evidence"))
    assert perf.get("status") == "ok"
    assert perf.get("window_end") == "2026-01-08"
    assert stable_perf.get("available_horizons") == [25]
    stable_horizons = _as_dict(stable_perf.get("horizons"))
    stable_h25 = _as_dict(stable_horizons.get("25"))
    assert stable_h25.get("delta_vs_equal_weight") == 0.04
    evidence_src = _as_dict(out.get("evidence_source_summary"))
    change_summary = _as_dict(out.get("change_reason_summary"))
    assert _as_dict(evidence_src.get("account_snapshot")).get("status") == "ok"
    assert _as_dict(evidence_src.get("performance_evidence")).get("status") == "ok"
    assert change_summary.get("legacy_unassigned_present") is True
    status_reason_counts = _as_dict(change_summary.get("status_reason_counts"))
    assert status_reason_counts.get("legacy_unassigned_present") == 2
    assert Path(str(_as_dict(out["artifacts"])["last_path"])).exists()


def test_team_seat_budget_defaults_to_sandbox_base_dir_for_research_ledger(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    sandbox_root = tmp_path / "temp" / "compare_sandbox" / "_research_accounts" / "cash_200000_demo"
    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-01-08",
        trader_types=["stable", "trend"],
        signals_list=[],
        account_config={
            "source": "research(compare_sandbox)",
            "total_value": 200000.0,
            "available_cash": 200000.0,
            "account_snapshot": {"path": str((sandbox_root / "account_snapshot_history" / "2026-01-08_account_snapshot.json").as_posix())},
            "seats": {},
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
        paths=TeamSeatBudgetPaths(base_dir=sandbox_root),
    )

    artifacts = _as_dict(out["artifacts"])
    assert Path(str(artifacts["last_path"])) == sandbox_root / "team_seat_budget_last.json"
    assert Path(str(artifacts["history_path"])) == sandbox_root / "team_seat_budget_history" / "2026-01-08_team_seat_budget.json"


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

    evidence_src = _as_dict(out.get("evidence_source_summary"))
    risk_summary = _as_dict(evidence_src.get("risk_hard_limits"))
    assert risk_summary.get("status") == "risk_capped"
    assert risk_summary.get("global_risk_blocked") is False
    assert risk_summary.get("allow_new_buy") is True
    assert risk_summary.get("permission_mode") == "capped_reentry"


def test_build_and_persist_team_seat_budget_snapshot_ignores_retired_legacy_unassigned_seat(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import (
        TeamSeatBudgetPaths,
        build_and_persist_team_seat_budget_snapshot,
    )

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    out = build_and_persist_team_seat_budget_snapshot(
        as_of_date="2026-04-10",
        trader_types=["stable"],
        signals_list=[],
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 100000.0,
            "available_cash": 91686.33,
            "account_snapshot": {"path": str((accounting_dir / "account_snapshot_last.json").as_posix())},
            "seats": {
                "legacy_unassigned": {
                    "cash": 91686.33,
                    "positions": {},
                }
            },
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

    change_summary = _as_dict(out.get("change_reason_summary"))
    assert change_summary.get("legacy_unassigned_present") is False


def test_default_plan_diagnostics_include_team_account_exposure_and_budget(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "low", "confidence": 0.7},
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260108")

    offline_eval_path = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    offline_eval_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-01-09T00:00:00Z",
                "window_end": "2026-01-08",
                "results": {
                        "stable__25": {"candidate": {"metrics": {"success": True, "total_return": 0.08, "max_drawdown": -0.03, "sharpe_ratio": 1.0, "trade_count": 2}}, "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}}, "effective_25d_evidence": {"status": "ok", "days_with_valid_decision": 25, "valid_decision_ratio": 1.0}},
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
        "account_snapshot": {"path": str((tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json").as_posix())},
        "seats": _formal_test_seats(
            total_cash=50000.0,
            positions_by_seat={
                "stable": {"000001.SZ": {"shares_total": 100.0}},
                "trend": {"000002.SZ": {"shares_total": 100.0}},
            },
        ),
        "seat_ownership_summary": {
            "owned_symbols": [],
            "shared_symbols": [],
            "legacy_unassigned_symbols": [],
            "owner_assignment_method": "snapshot_position_rows_v1",
        },
    }
    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        candidate_ohlcv_lookback_days=30,
        offline_eval_report_path=str(offline_eval_path.as_posix()),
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

    plan_path = resolve_current_formal_team_plan_path(out_dir)
    assert plan_path is not None
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    diag = _as_dict(payload.get("diagnostics"))
    exposure = _as_dict(diag.get("team_account_exposure"))
    budget = _as_dict(diag.get("team_seat_budget"))
    assert exposure.get("exposure_version") == "team_account_exposure_v1"
    assert _as_dict(exposure.get("industry_exposure")).get("status") == "ok"
    assert _as_dict(exposure.get("theme_exposure")).get("status") == "ok"
    assert budget.get("budget_version") == "team_seat_budget_v1"
    assert budget.get("apply_mode_effective") == "preview"
    budget_seats = _as_dict(budget.get("seats"))
    stable_budget = _as_dict(budget_seats.get("stable"))
    assert _as_dict(budget.get("performance_evidence")).get("window_end") == "2026-01-08"
    assert _as_dict(stable_budget.get("performance_evidence")).get("available_horizons") == [25]
    assert set(budget_seats.keys()) >= {"stable", "trend", "opportunistic", "explorer"}
    per_trader = _as_dict(diag.get("per_trader"))
    stable_diag = _as_dict(per_trader.get("stable"))
    trend_diag = _as_dict(per_trader.get("trend"))
    assert isinstance(stable_diag, dict)
    assert isinstance(trend_diag, dict)
    trader_evidence = _as_dict(payload.get("trader_evidence"))
    seat_state_snapshot_summary = _as_dict(trader_evidence.get("seat_state_snapshot_summary"))
    seat_state_snapshot_by_trader = _as_dict(trader_evidence.get("seat_state_snapshot_summary_by_trader"))
    stable_seat_state_snapshot = _as_dict(seat_state_snapshot_by_trader.get("stable"))
    assert seat_state_snapshot_summary.get("seat_count") == 4
    assert _as_dict(seat_state_snapshot_summary.get("source_versions")).get("budget_version") == "team_seat_budget_v1"
    assert stable_seat_state_snapshot.get("seat_id") == "stable"
    assert isinstance(stable_seat_state_snapshot.get("assigned_signal_count"), int)
    assert stable_seat_state_snapshot.get("assigned_signal_count") == 0
    assert _as_dict(stable_seat_state_snapshot.get("positions_summary")).get("symbol_count") == 1
    assert Path(str(_as_dict(exposure.get("artifacts")).get("last_path") or "")).exists()
    assert Path(str(_as_dict(budget.get("artifacts")).get("last_path") or "")).exists()
    plan_inputs_out = _as_dict(payload.get("plan_inputs"))
    default_plan_inputs = _as_dict(plan_inputs_out.get("default"))
    portfolio_context = _as_dict(default_plan_inputs.get("portfolio_context"))
    seat_state_snapshot = _as_dict(portfolio_context.get("seat_state_snapshot"))
    assert seat_state_snapshot.get("facts_only") is True
    assert seat_state_snapshot.get("read_only") is True
    assert seat_state_snapshot.get("as_of_date") == "2026-01-08"
    seat_state_source_versions = _as_dict(seat_state_snapshot.get("source_versions"))
    assert seat_state_source_versions.get("budget_version") == "team_seat_budget_v1"
    assert seat_state_source_versions.get("exposure_version") == "team_account_exposure_v1"
    assert _as_dict(seat_state_snapshot.get("artifacts")).get("account_snapshot_last_path") == str(
        (tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json").as_posix()
    )
    stable_snapshot = _as_dict(_as_dict(seat_state_snapshot.get("seats")).get("stable"))
    assert stable_snapshot.get("owner_trader") == "stable"
    assert stable_snapshot.get("status") in {"active", "limited", "frozen"}
    assert isinstance(stable_snapshot.get("constraints_applied"), list)
    assert isinstance(stable_snapshot.get("positions_summary"), dict)
    assert "approved_buying_power" in stable_snapshot
    cv = _as_dict(diag.get("contract_validation"))
    assert cv.get("ok") is True
    assert cv.get("issues") == []


def test_window_end_plan_diagnostics_snapshot_includes_team_budget_and_exposure_summaries(tmp_path: Path) -> None:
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
                    "account_snapshot": {"status": "missing", "path": None, "seat_count": 0},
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

    out = _build_window_end_plan_diagnostics_snapshot(
        plan_root=plan_root,
        window_end_day=date.fromisoformat("2026-01-08"),
        trader_types=["default"],
    )

    by_trader = _as_dict(out.get("by_trader"))
    default_trader = _as_dict(by_trader.get("default"))
    diag = _as_dict(default_trader.get("diagnostics"))
    exposure_summary = _as_dict(diag.get("team_account_exposure_summary"))
    budget_summary = _as_dict(diag.get("team_seat_budget_summary"))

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
    change_reason_summary = _as_dict(budget_summary.get("change_reason_summary"))
    evidence_source_summary = _as_dict(budget_summary.get("evidence_source_summary"))
    status_reason_counts = _as_dict(change_reason_summary.get("status_reason_counts"))
    assert status_reason_counts.get("industry_crowding") == 1
    assert status_reason_counts.get("same_symbol_multi_seat_crowding") == 1
    assert status_reason_counts.get("no_owned_signals_today") == 1
    assert (evidence_source_summary.get("account_snapshot_status") or "") == "missing"
    assert (evidence_source_summary.get("account_exposure_status") or "") == "ok"
    assert (evidence_source_summary.get("performance_evidence_status") or "") == "ok"
    assert (evidence_source_summary.get("risk_hard_limits_status") or "") == "unknown"
    assert budget_summary.get("top_constraints") == [
        {"reason": "industry_crowding", "seat_count": 2},
        {"reason": "no_owned_signals_today", "seat_count": 1},
        {"reason": "same_symbol_multi_seat_crowding", "seat_count": 1},
    ]
    explicit_sell_summary = _as_dict(diag.get("explicit_sell_summary"))
    assert explicit_sell_summary.get("sell_signal_count") == 1
    assert explicit_sell_summary.get("sell_order_count") == 1
    assert explicit_sell_summary.get("missing_sell_order_count") == 0
    assert explicit_sell_summary.get("owner_traders_preview") == ["stable"]
    reduce_summary = _as_dict(diag.get("reduce_summary"))
    assert reduce_summary.get("reduce_signal_count") == 1
    assert reduce_summary.get("reduce_order_count") == 1
    assert reduce_summary.get("missing_reduce_order_count") == 0
    assert reduce_summary.get("owner_traders_preview") == ["trend"]


def test_default_plan_preseeds_named_seat_snapshot_before_team_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        m,
        "try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "low", "confidence": 0.7},
    )
    monkeypatch.setattr(udm, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())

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
        self: Any,
        snapshot: Any,
        *,
        as_of_date: Any,
        market_env_trader_suggestions: Any = None,
        plan_inputs: Any = None,
        account_config: Any = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        _ = (self, snapshot, as_of_date, market_env_trader_suggestions, account_config)
        default_payload = _as_dict(_as_dict(plan_inputs).get("default"))
        portfolio_context = _as_dict(default_payload.get("portfolio_context"))
        captured["seat_state_snapshot"] = portfolio_context.get("seat_state_snapshot")
        return {}, {"reason": "captured_no_team_signals"}

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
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
            "account_snapshot": {"path": str((tmp_path / "runtime_data" / "accounting" / "account_snapshot_last.json").as_posix())},
            "seats": _formal_test_seats(total_cash=91741.71),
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

    seat_state_snapshot = _as_dict(captured.get("seat_state_snapshot"))
    seats = _as_dict(seat_state_snapshot.get("seats"))
    assert _as_float(_as_dict(seats.get("stable")).get("approved_buying_power")) > 0.0
    assert _as_float(_as_dict(seats.get("trend")).get("approved_buying_power")) > 0.0
    assert _as_float(_as_dict(seats.get("opportunistic")).get("approved_buying_power")) > 0.0
    assert _as_float(_as_dict(seats.get("explorer")).get("approved_buying_power")) > 0.0


def test_default_order_builder_uses_live_team_budget_snapshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    monkeypatch.setattr(m, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260417")

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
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
        self: Any,
        snapshot: Any,
        *,
        as_of_date: Any,
        market_env_trader_suggestions: Any = None,
        plan_inputs: Any = None,
        account_config: Any = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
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
        as_of_date: Any,
        cfg: Any,
        portfolio: Any,
        shares_by_symbol: Any,
        signals: Any,
        seat_state_snapshot: Any = None,
        risk_hard_limits: Any = None,
        enable_rebalance: bool = False,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        _ = (as_of_date, cfg, portfolio, shares_by_symbol, signals, risk_hard_limits, enable_rebalance)
        captured["seat_state_snapshot"] = seat_state_snapshot
        return [], {"status": "captured", "summary": {"status": "success", "reason_code": "no_orders"}}

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)
    monkeypatch.setattr(m, "build_executable_orders_from_signals", _fake_build_executable_orders_from_signals)

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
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
            "account_snapshot": {"path": str((accounting_dir / "account_snapshot_last.json").as_posix())},
            "seats": _formal_test_seats(total_cash=91741.71),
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

    seat_state_snapshot = _as_dict(captured.get("seat_state_snapshot"))
    seats = _as_dict(seat_state_snapshot.get("seats"))
    trend_row = _as_dict(seats.get("trend"))
    explorer_row = _as_dict(seats.get("explorer"))
    assert trend_row.get("status") == "active"
    assert "no_owned_signals_today" not in _as_list(trend_row.get("constraints_applied"))
    assert _as_float(trend_row.get("approved_buying_power")) > 0.0
    assert explorer_row.get("status") == "active"


def test_default_order_builder_live_team_budget_ignores_retired_arbitration_weights(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("TRAD_DATA_DIR", str((tmp_path / "trad_data").as_posix()))
    monkeypatch.setattr(
        "zservices.trading.team_account_exposure_service.get_local_unified_data_manager",
        lambda force_new=False: _FakeLocalExposureUDM(),
    )
    monkeypatch.setattr(m, "get_unified_data_manager", lambda: _FakeUnifiedDataManager())
    monkeypatch.setattr(m, "try_get_last_close_price", lambda data_manager, symbol, as_of_date: 10.0)
    _prepare_stock_basic_snapshot(tmp_path, as_of_yyyymmdd="20260417")

    runtime_dir = tmp_path / "runtime_data"
    accounting_dir = runtime_dir / "accounting"
    accounting_dir.mkdir(parents=True, exist_ok=True)
    weights_path = runtime_dir / "trading_plan_arbitration_weights_last.json"
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-04-17T00:00:00Z",
                "as_of_date": "2026-04-17",
                "window_end": "2026-04-17",
                "mode": "offline_eval_applied",
                "execution_semantics": "named_seat_t1_open_paper_venue_v1", "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "weights": {
                    "stable": 0.10,
                    "trend": 0.10,
                    "opportunistic": 0.45,
                    "explorer": 0.35,
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
                    "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
                    "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
                    "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
                }
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    captured: dict[str, Any] = {}

    def _fake_build_team_signals(
        self: Any,
        snapshot: Any,
        *,
        as_of_date: Any,
        market_env_trader_suggestions: Any = None,
        plan_inputs: Any = None,
        account_config: Any = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        _ = (self, snapshot, as_of_date, market_env_trader_suggestions, plan_inputs, account_config)
        return (
            {
                "000001.SZ": {"target_position": 0.04, "owner_trader": "stable", "seat_id": "stable"},
                "000002.SZ": {"target_position": 0.04, "owner_trader": "trend", "seat_id": "trend"},
                "000003.SZ": {
                    "target_position": 0.04,
                    "owner_trader": "opportunistic",
                    "seat_id": "opportunistic",
                },
                "000004.SZ": {"target_position": 0.04, "owner_trader": "explorer", "seat_id": "explorer"},
            },
            {"per_trader": {"stable": {}, "trend": {}, "opportunistic": {}, "explorer": {}}},
        )

    def _fake_build_executable_orders_from_signals(
        *,
        as_of_date: Any,
        cfg: Any,
        portfolio: Any,
        shares_by_symbol: Any,
        signals: Any,
        seat_state_snapshot: Any = None,
        risk_hard_limits: Any = None,
        enable_rebalance: bool = False,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        _ = (as_of_date, cfg, portfolio, shares_by_symbol, signals, risk_hard_limits, enable_rebalance)
        captured["seat_state_snapshot"] = seat_state_snapshot
        return [], {"status": "captured", "summary": {"status": "success", "reason_code": "no_orders"}}

    monkeypatch.setattr(m.TeamDecisionCoordinator, "build_team_signals", _fake_build_team_signals)
    monkeypatch.setattr(m, "build_executable_orders_from_signals", _fake_build_executable_orders_from_signals)

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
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
            "account_snapshot": {"path": str((accounting_dir / "account_snapshot_last.json").as_posix())},
            "seats": _formal_test_seats(total_cash=91741.71),
            "seat_ownership_summary": {
                "owned_symbols": [],
                "shared_symbols": [],
                "legacy_unassigned_symbols": [],
                "owner_assignment_method": "snapshot_position_rows_v1",
            },
        },
        output_dir=str(out_dir),
        plan_inputs={"default": {"candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}}},
        config=cfg,
        prefer_governed_output=False,
    )

    seat_state_snapshot = _as_dict(captured.get("seat_state_snapshot"))
    seats = _as_dict(seat_state_snapshot.get("seats"))
    stable_row = _as_dict(seats.get("stable"))
    opportunistic_row = _as_dict(seats.get("opportunistic"))
    explorer_row = _as_dict(seats.get("explorer"))
    assert _as_float(opportunistic_row.get("approved_buying_power")) == _as_float(stable_row.get("approved_buying_power"))
    assert _as_float(explorer_row.get("approved_buying_power")) == _as_float(stable_row.get("approved_buying_power"))
    assert str(opportunistic_row.get("status")) == "active"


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

    seats = _as_dict(out.get("seats"))
    trend_row = _as_dict(seats.get("trend"))

    assert trend_row.get("status") == "limited"
    constraints_applied = _as_list(trend_row.get("constraints_applied"))
    assert "no_owned_signals_today" in constraints_applied
    assert "shared_only_team_opportunity" in constraints_applied
    assert _as_float(trend_row.get("max_new_risk_this_cycle")) > 0.0


def test_team_seat_budget_ignores_retired_arbitration_weights_by_default(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-03T00:00:00Z",
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "execution_semantics": "named_seat_t1_open_paper_venue_v1", "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "weights": {
                    "stable": 0.10,
                    "trend": 0.10,
                    "opportunistic": 0.45,
                    "explorer": 0.35,
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
            {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic"},
            {"symbol": "000004.SZ", "owner_trader": "explorer", "seat_id": "explorer"},
        ],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
    )

    seats = _as_dict(out.get("seats"))
    assert str(out.get("mode")) == "production_equal_seat_budget_v1"
    assert all(
        round(_as_float(_as_dict(seats.get(trader)).get("nav_target_ratio")), 3)
        == 0.225
        for trader in ("stable", "trend", "opportunistic", "explorer")
    )
    arb = _as_dict(out.get("arbitration_weights"))
    assert str(arb.get("mode_effective")) == "equal"
    assert str(arb.get("weights_source")) == "production_equal_seat"


def test_team_seat_budget_uses_fixed_equal_seats_for_research_fair25d(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
        evaluation_seat_allocation_mode="equal_seat",
    )
    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
            {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic"},
            {"symbol": "000004.SZ", "owner_trader": "explorer", "seat_id": "explorer"},
        ],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
    )

    budget = _as_dict(out.get("global_budget"))
    assert _as_dict(budget.get("nav_target_ratio_by_seat")) == {
        "stable": 0.225,
        "trend": 0.225,
        "opportunistic": 0.225,
        "explorer": 0.225,
    }
    arb = _as_dict(out.get("arbitration_weights"))
    assert arb.get("weights_source") == "research_equal_seat"
    assert arb.get("evaluation_seat_allocation_mode") == "equal_seat"


def test_research_equal_seat_budget_follows_own_snapshot_seats_not_team_nav(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
        evaluation_seat_allocation_mode="equal_seat",
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
        ],
        account_config={
            "source": "research",
            "total_value": 200000.0,
            "available_cash": 200000.0,
            "account_snapshot": {"path": str(tmp_path / "research_accounting" / "account_snapshot_last.json")},
            "seats": {
                "stable": {
                    "cash": 20000.0,
                    "reserved_cash": 1000.0,
                    "deployable_cash": 19000.0,
                    "positions": {
                        "000001.SZ": {
                            "shares_total": 100.0,
                            "avg_cost": 100.0,
                            "market_value": 10000.0,
                            "market_value_status": "ok",
                        }
                    },
                },
                "trend": {"cash": 50000.0, "reserved_cash": 0.0, "deployable_cash": 50000.0, "positions": {}},
            },
        },
        cfg=cfg,
        account_exposure={},
    )

    seats = _as_dict(out.get("seats"))
    assert _as_float(_as_dict(seats.get("stable")).get("deployable_cash_limit_value")) == 17000.0
    assert _as_float(_as_dict(seats.get("trend")).get("deployable_cash_limit_value")) == 45000.0


def test_production_equal_seat_budget_allocates_shared_cash_by_market_value_gap(
    tmp_path: Path,
) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    market_values = {
        "stable": 60000.0,
        "trend": 50000.0,
        "opportunistic": 40000.0,
        "explorer": 50000.0,
    }
    signals = [
        {
            "symbol": f"{index:06d}.SZ",
            "owner_trader": trader,
            "seat_id": trader,
        }
        for index, trader in enumerate(market_values, start=1)
    ]

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=list(market_values),
        signals_list=signals,
        account_config={
            "source": "ssot(runtime_data/accounting)",
            "total_value": 280000.0,
            "available_cash": 80000.0,
            "account_snapshot": {"path": str(tmp_path / "accounting" / "account_snapshot_last.json")},
            "seats": {
                trader: {
                    "cash": 0.0,
                    "reserved_cash": 0.0,
                    "deployable_cash": 0.0,
                    "positions": {
                        f"{index:06d}.SZ": {
                            "shares_total": 100.0,
                            "market_value": market_value,
                            "market_value_status": "ok",
                        }
                    },
                }
                for index, (trader, market_value) in enumerate(market_values.items(), start=1)
            },
        },
        cfg=SimpleNamespace(
            target_gross_exposure=1.0,
            exposure_cap=0.9,
            max_position_size=0.3,
            max_orders_per_trader=3,
        ),
        account_exposure={},
    )

    seats = _as_dict(out.get("seats"))
    expected_headroom = {
        "stable": 3000.0,
        "trend": 13000.0,
        "opportunistic": 23000.0,
        "explorer": 13000.0,
    }
    assert out.get("mode") == "production_equal_seat_budget_v1"
    for trader, expected in expected_headroom.items():
        row = _as_dict(seats.get(trader))
        assert _as_float(row.get("current_position_market_value")) == market_values[trader]
        assert _as_float(row.get("gross_exposure_headroom_value")) == expected
        assert _as_float(row.get("max_new_risk_this_cycle")) == expected
        assert _as_float(row.get("deployable_cash_limit_value")) == expected
    inputs = _as_dict(out.get("inputs"))
    assert _as_float(inputs.get("shared_deployable_cash")) == 80000.0
    assert sum(expected_headroom.values()) == 52000.0


def test_team_seat_budget_performance_evidence_follows_research_arbitration_source(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    research_report = tmp_path / "runtime_data" / "trading_plan_offline_eval_history" / "research_eval.json"
    research_report.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    for trader, total_return in {
        "stable": 0.08,
        "trend": 0.05,
        "opportunistic": 0.30,
        "explorer": 0.22,
    }.items():
        results[f"{trader}__25"] = {
            "candidate": {
                "metrics": {
                    "success": True,
                    "total_return": total_return,
                    "max_drawdown": -0.04,
                    "sharpe_ratio": 1.0,
                    "trade_count": 4,
                }
            },
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.0}}},
            "plan_days_expected": 25,
            "plan_days_present": 25,
            "plan_missing_days_count": 0,
            "plan_coverage_ratio": 1.0,
            "effective_25d_evidence": {
                "status": "ok",
                "days_with_valid_decision": 25,
                "valid_decision_ratio": 1.0,
            },
        }
    research_report.write_text(
        json.dumps(
            {
                "window_end": "2026-07-03",
                "generated_at": "2026-07-06T08:03:21Z",
                "results": results,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-07T07:35:56Z",
                "as_of_date": "2026-07-06",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "weights": {
                    "stable": 0.24,
                    "trend": 0.18,
                    "opportunistic": 0.26,
                    "explorer": 0.32,
                },
                "meta": {
                    "evidence_source": "research_current_incumbents_fair25d",
                    "source_meta": {
                        "offline_eval_report_path": str(research_report.as_posix()),
                    },
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-06",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
            {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic"},
            {"symbol": "000004.SZ", "owner_trader": "explorer", "seat_id": "explorer"},
        ],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
        offline_eval_report_path=str(research_report.as_posix()),
    )

    perf = _as_dict(out.get("performance_evidence"))
    assert perf.get("window_end") == "2026-07-03"
    stable_perf = _as_dict(_as_dict(perf.get("by_trader")).get("stable"))
    assert stable_perf.get("status") == "ok"
    stable_h25 = _as_dict(_as_dict(stable_perf.get("horizons")).get("25"))
    assert stable_h25.get("effective_25d_evidence_status") == "ok"
    evidence_source_summary = _as_dict(out.get("evidence_source_summary"))
    performance_evidence = _as_dict(evidence_source_summary.get("performance_evidence"))
    assert performance_evidence.get("report_path") == str(
        research_report.as_posix()
    )


def test_team_seat_budget_does_not_apply_retired_arbitration_weights(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-03T00:00:00Z",
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "execution_semantics": "named_seat_t1_open_paper_venue_v1", "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "weights": {
                    "stable": 0.10,
                    "trend": 0.10,
                    "opportunistic": 0.45,
                    "explorer": 0.35,
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
            {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic"},
            {"symbol": "000004.SZ", "owner_trader": "explorer", "seat_id": "explorer"},
        ],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
    )

    seats = _as_dict(out.get("seats"))
    assert str(out.get("mode")) == "production_equal_seat_budget_v1"
    assert all(
        round(_as_float(_as_dict(seats.get(trader)).get("nav_target_ratio")), 3)
        == 0.225
        for trader in ("stable", "trend", "opportunistic", "explorer")
    )
    assert round(_as_float(_as_dict(seats.get("opportunistic")).get("reserved_cash_cap_value")), 0) == 45000.0
    arb = _as_dict(out.get("arbitration_weights"))
    assert str(arb.get("mode_effective")) == "equal"
    assert str(arb.get("weights_source")) == "production_equal_seat"


def test_team_seat_budget_ignores_stale_retired_arbitration_artifact(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-03T00:00:00Z",
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_applied",
                "weights": {
                    "stable": 0.10,
                    "trend": 0.10,
                    "opportunistic": 0.45,
                    "explorer": 0.35,
                },
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
    )

    arb = _as_dict(out.get("arbitration_weights"))
    assert str(arb.get("mode_effective")) == "equal"
    assert str(arb.get("reason")) == "production_fixed_equal_seat"
    assert _as_dict(arb.get("weights_candidate")) == {
        "stable": 0.25,
        "trend": 0.25,
        "opportunistic": 0.25,
        "explorer": 0.25,
    }


def test_team_seat_budget_ignores_blocked_retired_arbitration_artifact(tmp_path: Path) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    weights_path = tmp_path / "runtime_data" / "trading_plan_arbitration_weights_last.json"
    weights_path.parent.mkdir(parents=True, exist_ok=True)
    weights_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-07-03T00:00:00Z",
                "as_of_date": "2026-07-03",
                "window_end": "2026-07-03",
                "mode": "offline_eval_evidence_insufficient_equal_fallback",
                "weights": {
                    "stable": 0.25,
                    "trend": 0.25,
                    "opportunistic": 0.25,
                    "explorer": 0.25,
                },
                "meta": {"blocked": True},
                "facts_only": True,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    cfg = SimpleNamespace(
        target_gross_exposure=1.0,
        exposure_cap=0.9,
        max_position_size=0.3,
        max_orders_per_trader=3,
    )

    out = build_team_seat_budget_snapshot(
        as_of_date="2026-07-03",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        signals_list=[
            {"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"},
            {"symbol": "000002.SZ", "owner_trader": "trend", "seat_id": "trend"},
            {"symbol": "000003.SZ", "owner_trader": "opportunistic", "seat_id": "opportunistic"},
            {"symbol": "000004.SZ", "owner_trader": "explorer", "seat_id": "explorer"},
        ],
        account_config={"source": "research", "total_value": 200000.0, "available_cash": 200000.0},
        cfg=cfg,
        account_exposure={},
    )

    arb = _as_dict(out.get("arbitration_weights"))
    assert str(arb.get("mode_effective")) == "equal"
    assert str(arb.get("status")) == "ok"
    assert str(arb.get("reason")) == "production_fixed_equal_seat"
    seats = _as_dict(out.get("seats"))
    assert round(_as_float(_as_dict(seats.get("stable")).get("nav_target_ratio")), 3) == 0.225
    assert round(_as_float(_as_dict(seats.get("explorer")).get("nav_target_ratio")), 3) == 0.225


def _research_nav_contract_inputs(
    tmp_path: Path, *, price: float = 50.0, shares: float = 1000.0,
) -> tuple[dict[str, object], dict[str, object], dict[str, pd.DataFrame]]:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    positions = {
        "000001.SZ": {
            "shares_total": shares,
            "sellable_shares": shares,
            "locked_shares_today": 0.0,
            "avg_cost": 44.0,
            "market_value": shares * price,
            "market_value_status": "ok",
        }
    } if shares else {}
    account: dict[str, object] = {
        "source": "research",
        "total_value": 200000.0,
        "available_cash": 200000.0,
        "account_snapshot": {"path": str(tmp_path / "research_accounting" / "account_snapshot_last.json")},
        "seats": {"stable": {
            "cash": 6000.0,
            "reserved_cash": 1000.0,
            "deployable_cash": 5000.0,
            "positions": positions,
        }},
    }
    budget = build_team_seat_budget_snapshot(
        as_of_date="2026-10-20",
        trader_types=["stable"],
        signals_list=[{"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"}],
        account_config=account,
        cfg=SimpleNamespace(
            target_gross_exposure=1.0, exposure_cap=0.9, max_position_size=0.3,
            max_orders_per_trader=3, evaluation_seat_allocation_mode="equal_seat",
        ),
        account_exposure={},
    )
    frames = {"000001.SZ": pd.DataFrame({"close": [price]}, index=pd.to_datetime(["2026-10-20"]))}
    return account, {"team_seat_budget": budget}, frames


def _research_nav_contract_snapshot(
    account: dict[str, object], diagnostics: dict[str, object],
) -> dict[str, object]:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_generate_plan_inputs import (
        build_plan_input_seat_state_snapshot,
    )

    snapshot = build_plan_input_seat_state_snapshot(
        as_of_date="2026-10-20", trader_type="stable", account_config=account,
        diagnostics=diagnostics, load_json=lambda _path: None,
    )
    assert snapshot is not None
    return snapshot


def _research_nav_contract_live(
    account: dict[str, object], snapshot: dict[str, object], frames: dict[str, pd.DataFrame],
) -> dict[str, object]:
    from zservices.training.rl_serving_runtime_observation import build_live_seat_runtime_state

    seat = _as_dict(_as_dict(account.get("seats")).get("stable"))
    positions = _as_dict(seat.get("positions"))
    return build_live_seat_runtime_state(
        trader_type="stable", as_of_date="2026-10-20", symbol_to_df=frames,
        ranked_symbols=["000001.SZ"],
        owned_symbol_positions={symbol: _as_dict(row) for symbol, row in positions.items()},
        portfolio_context={"seat_state_snapshot": snapshot}, seat_symbol_count=1,
    )


@pytest.mark.parametrize(("price", "shares"), [(50.0, 1000.0), (40.0, 1000.0), (50.0, 0.0)])
def test_research_nav_budget_feature_serving_and_raw_share_current_equity(
    tmp_path: Path, price: float, shares: float,
) -> None:
    from zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_order_builder import (
        _resolve_explicit_seat_planning_context,
    )

    account, diagnostics, frames = _research_nav_contract_inputs(tmp_path, price=price, shares=shares)
    before = json.dumps([account, diagnostics], sort_keys=True)
    nav = 6000.0 + shares * price
    snapshot = _research_nav_contract_snapshot(account, diagnostics)
    seat = _as_dict(_as_dict(snapshot.get("seats")).get("stable"))
    feature = _as_dict(seat.get("feature_snapshot"))
    budget = _as_dict(diagnostics.get("team_seat_budget"))
    budget_seat = _as_dict(_as_dict(budget.get("seats")).get("stable"))
    assert budget_seat.get("reserved_cash_cap_value") == pytest.approx(nav)
    assert budget_seat.get("deployable_cash_limit_value") == pytest.approx(min(5000.0, max(0.0, nav * 0.9 - shares * price)))
    assert feature.get("total_capital_estimate") == pytest.approx(nav)
    assert seat.get("committed_capital") == pytest.approx(shares * 44.0)
    assert seat.get("cash") == 6000.0
    assert seat.get("deployable_cash") == 5000.0
    assert seat.get("reserved_cash") == 1000.0
    live = _research_nav_contract_live(account, snapshot, frames)
    assert live.get("status") == "ready"
    assert live.get("total_capital_estimate") == pytest.approx(nav)
    assert live.get("balance_cash") == 6000.0
    position = _as_dict(_as_dict(live.get("position_rows")).get("000001.SZ"))
    assert _as_float(position.get("current_position_ratio")) == pytest.approx(shares * price / nav)
    context = _resolve_explicit_seat_planning_context(
        signals={"000001.SZ": {"seat_id": "stable"}}, seat_state_snapshot=snapshot,
    )
    assert context is not None
    target = 0.37
    scale = _as_float(seat.get("seat_to_account_position_scale"))
    assert target * scale * context["decision_value"] == pytest.approx(target * nav)
    assert _research_nav_contract_snapshot(account, diagnostics) == snapshot
    assert _research_nav_contract_live(account, snapshot, frames) == live
    assert json.dumps([account, diagnostics], sort_keys=True) == before


@pytest.mark.parametrize(("field", "value"), [
    ("reserved_cash_cap_value", None), ("reserved_cash_cap_value", float("nan")),
    ("reserved_cash_cap_value", float("inf")), ("reserved_cash_cap_value", 0.0),
    ("reserved_cash_cap_value", 56001.0), ("current_position_market_value", None),
    ("current_position_market_value", float("nan")), ("current_position_market_value", float("inf")),
    ("current_position_market_value", -1.0), ("current_position_market_value", 50001.0),
    ("position_market_value_status", "missing_price"),
])
def test_research_nav_plan_input_refuses_unavailable_or_inconsistent_budget(
    tmp_path: Path, field: str, value: object,
) -> None:
    account, diagnostics, _frames = _research_nav_contract_inputs(tmp_path)
    budget = _as_dict(diagnostics.get("team_seat_budget"))
    seat = _as_dict(_as_dict(budget.get("seats")).get("stable"))
    seat[field] = value
    budget["seats"] = {"stable": seat}
    diagnostics["team_seat_budget"] = budget
    with pytest.raises(ValueError, match="research_seat_nav_unavailable:stable"):
        _research_nav_contract_snapshot(account, diagnostics)
    good_account, good_diagnostics, _ = _research_nav_contract_inputs(tmp_path)
    good = _research_nav_contract_snapshot(good_account, good_diagnostics)
    assert _as_dict(_as_dict(_as_dict(good.get("seats")).get("stable")).get("feature_snapshot")).get("total_capital_estimate") == 56000.0


@pytest.mark.parametrize(("field", "value"), [
    ("total_capital_estimate", None), ("total_capital_estimate", float("nan")),
    ("total_capital_estimate", float("inf")), ("total_capital_estimate", 0.0),
    ("total_capital_estimate", 56001.0), ("cash", None), ("cash", float("nan")),
    ("cash", float("inf")), ("cash", -1.0), ("reserved_cash", -1.0),
    ("reserved_cash", float("nan")), ("reserved_cash", float("inf")),
    ("reserved_cash", 6001.0),
])
def test_research_nav_serving_rejects_stale_feature_and_recovers_on_valid_retry(
    tmp_path: Path, field: str, value: object,
) -> None:
    account, diagnostics, frames = _research_nav_contract_inputs(tmp_path)
    snapshot = _research_nav_contract_snapshot(account, diagnostics)
    seat = _as_dict(_as_dict(snapshot.get("seats")).get("stable"))
    if field == "total_capital_estimate":
        feature = _as_dict(seat.get("feature_snapshot"))
        feature[field] = value
        seat["feature_snapshot"] = feature
    else:
        seat[field] = value
    snapshot["seats"] = {"stable": seat}
    assert _research_nav_contract_live(account, snapshot, frames) == {
        "status": "error", "reason": "research_seat_nav_unavailable",
    }
    valid = _research_nav_contract_snapshot(account, diagnostics)
    assert _research_nav_contract_live(account, valid, frames).get("status") == "ready"


def test_formal_plan_input_and_serving_keep_existing_capital_branch(tmp_path: Path) -> None:
    account, diagnostics, frames = _research_nav_contract_inputs(tmp_path)
    budget = _as_dict(diagnostics.get("team_seat_budget"))
    budget["mode"] = "production_equal_seat_budget_v1"
    budget["arbitration_weights"] = {}
    budget_seat = _as_dict(_as_dict(budget.get("seats")).get("stable"))
    budget_seat["reserved_cash_cap_value"] = 45000.0
    budget["seats"] = {"stable": budget_seat}
    diagnostics["team_seat_budget"] = budget
    snapshot = _research_nav_contract_snapshot(account, diagnostics)
    seat = _as_dict(_as_dict(snapshot.get("seats")).get("stable"))
    assert "seat_to_account_position_scale" not in seat
    feature = _as_dict(seat.get("feature_snapshot"))
    assert feature.get("total_capital_estimate") == pytest.approx(45400.0)
    live = _research_nav_contract_live(account, snapshot, frames)
    assert live.get("status") == "ready"
    assert live.get("total_capital_estimate") == pytest.approx(50400.0)
    assert live.get("balance_cash") == pytest.approx(_as_float(seat.get("deployable_cash")) + 1000.0)


def test_research_nav_serving_keeps_total_cash_when_deployable_is_risk_limited(tmp_path: Path) -> None:
    account, diagnostics, frames = _research_nav_contract_inputs(tmp_path)
    account_seat = _as_dict(_as_dict(account.get("seats")).get("stable"))
    account_seat["deployable_cash"] = 400.0
    account["seats"] = {"stable": account_seat}
    snapshot = _research_nav_contract_snapshot(account, diagnostics)
    live = _research_nav_contract_live(account, snapshot, frames)
    assert live.get("status") == "ready"
    assert live.get("deployable_cash") == 400.0
    assert live.get("balance_cash") == 6000.0
    assert live.get("total_capital_estimate") == 56000.0


@pytest.mark.parametrize("field", ["cash", "reserved_cash", "deployable_cash", "market_value"])
@pytest.mark.parametrize("value", [float("nan"), float("inf"), -1.0])
def test_research_nav_budget_never_publishes_usable_capital_from_invalid_facts(
    tmp_path: Path, field: str, value: float,
) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    account, _diagnostics, _frames = _research_nav_contract_inputs(tmp_path)
    seat = _as_dict(_as_dict(account.get("seats")).get("stable"))
    if field == "market_value":
        position = _as_dict(_as_dict(seat.get("positions")).get("000001.SZ"))
        position[field] = value
        seat["positions"] = {"000001.SZ": position}
    else:
        seat[field] = value
    account["seats"] = {"stable": seat}
    budget = build_team_seat_budget_snapshot(
        as_of_date="2026-10-20", trader_types=["stable"],
        signals_list=[{"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"}],
        account_config=account, account_exposure={},
        cfg=SimpleNamespace(target_gross_exposure=1.0, exposure_cap=0.9, evaluation_seat_allocation_mode="equal_seat"),
    )
    budget_seat = _as_dict(_as_dict(budget.get("seats")).get("stable"))
    assert budget_seat.get("reserved_cash_cap_value") is None
    assert budget_seat.get("max_new_risk_this_cycle") == 0.0
    with pytest.raises(ValueError, match="research_seat_nav_unavailable:stable"):
        _research_nav_contract_snapshot(account, {"team_seat_budget": budget})


def test_research_nav_plan_input_requires_named_account_seat(tmp_path: Path) -> None:
    account, diagnostics, _frames = _research_nav_contract_inputs(tmp_path)
    account["seats"] = {}
    with pytest.raises(ValueError, match="research_seat_nav_unavailable:stable"):
        _research_nav_contract_snapshot(account, diagnostics)


@pytest.mark.parametrize("overflow_source", ["position_sum", "cash_plus_market_value"])
def test_research_nav_budget_rejects_overflow_of_finite_components(
    tmp_path: Path, overflow_source: str,
) -> None:
    from zservices.trading.team_seat_budget_snapshot_service import build_team_seat_budget_snapshot

    account, _diagnostics, _frames = _research_nav_contract_inputs(tmp_path)
    seat = _as_dict(_as_dict(account.get("seats")).get("stable"))
    first = _as_dict(_as_dict(seat.get("positions")).get("000001.SZ"))
    first["market_value"] = 1e308
    positions = {"000001.SZ": first}
    if overflow_source == "position_sum":
        positions["000002.SZ"] = dict(first)
    else:
        seat["cash"] = 1e308
    seat["positions"] = positions
    account["seats"] = {"stable": seat}
    budget = build_team_seat_budget_snapshot(
        as_of_date="2026-10-20", trader_types=["stable"],
        signals_list=[{"symbol": "000001.SZ", "owner_trader": "stable", "seat_id": "stable"}],
        account_config=account, account_exposure={},
        cfg=SimpleNamespace(target_gross_exposure=1.0, exposure_cap=0.9, evaluation_seat_allocation_mode="equal_seat"),
    )
    budget_seat = _as_dict(_as_dict(budget.get("seats")).get("stable"))
    assert budget_seat.get("reserved_cash_cap_value") is None
    assert budget_seat.get("max_new_risk_this_cycle") == 0.0
    with pytest.raises(ValueError, match="research_seat_nav_unavailable:stable"):
        _research_nav_contract_snapshot(account, {"team_seat_budget": budget})
