"""
文件路径：tests/unit/zservices/test_trading_plan_backfill_service.py
文件名：test_trading_plan_backfill_service.py
文件职责：
- 回归保护：缺失 trader plan 的补链服务只补缺口，不覆盖既有历史计划；
- 验证研究补算与正式目录只读盘点的边界。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest


@pytest.mark.parametrize("target_kind", ["root", "root_alias", "date_alias"])
def test_backfill_refuses_formal_write_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    target_kind: str,
) -> None:
    from zservices.trading import trading_plan_backfill_service as svc

    monkeypatch.chdir(tmp_path)
    formal_root = tmp_path / "reports" / "trader_plans"
    day = "2026-01-08"
    formal_root.mkdir(parents=True)
    plan_root = formal_root
    if target_kind == "root_alias":
        plan_root = tmp_path / "alias"
        plan_root.symlink_to(formal_root, target_is_directory=True)
    elif target_kind == "date_alias":
        plan_root = tmp_path / "research"
        plan_root.mkdir()
        (plan_root / day).symlink_to(formal_root / day, target_is_directory=True)
    monkeypatch.setattr(
        svc, "get_calendar_service",
        lambda: SimpleNamespace(get_trading_days=lambda **_: SimpleNamespace(trading_days=[day])),
    )

    with pytest.raises(ValueError, match="formal_plan_backfill_requires_scheduler"):
        svc.backfill_missing_trader_plans(
            plan_root=str(plan_root), snapshot_root="snapshots", account_snapshot_root=None,
            start_date=day, end_date=day, horizon_trading_days=1, dry_run=False,
        )
    assert not (formal_root / day).exists()


def test_backfill_formal_dry_run_does_not_create_missing_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_backfill_service as svc

    monkeypatch.chdir(tmp_path)
    day = "2026-01-08"
    formal_root = Path("reports/trader_plans")
    monkeypatch.setattr(
        svc, "get_calendar_service",
        lambda: SimpleNamespace(get_trading_days=lambda **_: SimpleNamespace(trading_days=[day])),
    )

    result = svc.backfill_missing_trader_plans(
        plan_root=str(formal_root), snapshot_root="snapshots", account_snapshot_root=None,
        start_date=day, end_date=day, horizon_trading_days=1, trader_types=["stable"], dry_run=True,
    )
    assert result.missing_files_total == 1
    assert result.days_with_missing_snapshot == 1
    assert not formal_root.exists()


@pytest.mark.parametrize("with_replay_config", [False, True])
def test_backfill_missing_trader_plans_only_writes_missing_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    with_replay_config: bool,
) -> None:
    from zservices.trading import trading_plan_backfill_service as svc

    plan_root = tmp_path / "reports" / "trader_plans"
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    (plan_root / "2026-01-08").mkdir(parents=True, exist_ok=True)
    snapshot_root.mkdir(parents=True, exist_ok=True)

    (snapshot_root / "2026-01-08_stock_selection_by_trader.json").write_text(
        json.dumps({"stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]}}}),
        encoding="utf-8",
    )
    existing_payload = {"trading_plan": {"status": "success", "reason": "already_exists"}}
    existing_path = plan_root / "2026-01-08" / "trading_plan_trend.json"
    existing_path.write_text(json.dumps(existing_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    class _FakeCalendar:
        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-08"])

    from zservices.trading.production_aligned_replay_service import build_replay_plan_generation_config

    replay_config = build_replay_plan_generation_config(generated_plan_root=plan_root) if with_replay_config else None
    received_configs: list[object] = []

    def _fake_generate_trading_plan_for_date(
        *,
        as_of_date: str,
        trader_types: list[str],
        account_config: Any,
        output_dir: str,
        plan_inputs: Any,
        prefer_governed_output: bool,
        config: object = None,
    ) -> None:
        _ = (account_config, plan_inputs, prefer_governed_output)
        received_configs.append(config)
        output = tmp_path / output_dir
        output.mkdir(parents=True, exist_ok=True)
        for trader_type in trader_types:
            svc.plan_path_for(
                plan_root=plan_root,
                as_of=svc._parse_iso_date(as_of_date),
                trader_type=str(trader_type),
            ).write_text(
                json.dumps({"trading_plan": {"status": "success", "as_of_date": as_of_date, "trader": trader_type}}),
                encoding="utf-8",
            )

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _FakeCalendar())
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_trading_plan_for_date)

    result = svc.backfill_missing_trader_plans(
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=None,
        start_date=None,
        end_date="2026-01-08",
        horizon_trading_days=60,
        trader_types=["default", "stable", "trend"],
        dry_run=False,
        plan_generation_config=replay_config,
    )

    assert result.considered_days == 1
    assert result.missing_files_total == 2
    assert result.files_written == 2
    assert result.errors == 0
    assert (plan_root / "2026-01-08" / "trading_plan_final.json").exists()
    assert (plan_root / "2026-01-08" / "trading_plan_stable.json").exists()
    assert json.loads(existing_path.read_text(encoding="utf-8")) == existing_payload
    assert received_configs == [replay_config]
    if replay_config is not None:
        assert replay_config.market_env_evidence_override is not None
        assert replay_config.market_env_evidence_override["source"] == "replay_pit_evidence_required"


def test_backfill_missing_trader_plans_does_not_rewrite_existing_no_signals(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import trading_plan_backfill_service as svc

    plan_root = tmp_path / "reports" / "trader_plans"
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    day_dir = plan_root / "2026-01-08"
    day_dir.mkdir(parents=True, exist_ok=True)
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-01-08_stock_selection_by_trader.json").write_text(
        json.dumps({"stock_selection_by_trader": {"stable": {"selected_symbols": []}}}),
        encoding="utf-8",
    )

    existing_payload = {
        "trading_plan": {"status": "no_signals", "reason": "no_positive_scores_legacy"},
        "plan_metadata": {"version": "historical"},
    }
    existing_path = day_dir / "trading_plan_stable.json"
    existing_path.write_text(json.dumps(existing_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    class _FakeCalendar:
        def get_trading_days(self, start_date: str, end_date: str) -> SimpleNamespace:
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-08"])

    def _fake_generate_trading_plan_for_date(**kwargs: Any) -> None:
        raise AssertionError(f"must not regenerate existing files: {kwargs}")

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _FakeCalendar())
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _fake_generate_trading_plan_for_date)

    result = svc.backfill_missing_trader_plans(
        plan_root=str(plan_root),
        snapshot_root=str(snapshot_root),
        account_snapshot_root=None,
        start_date=None,
        end_date="2026-01-08",
        horizon_trading_days=1,
        trader_types=["stable"],
        dry_run=False,
        rewrite_no_signals_reason="no_positive_scores",
    )

    assert result.missing_files_total == 0
    assert result.files_written == 0
    assert result.errors == 0
    assert json.loads(existing_path.read_text(encoding="utf-8")) == existing_payload


def test_plan_path_for_default_accepts_final_only_current_formal(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_backfill_service as svc

    plan_root = tmp_path / "reports" / "trader_plans"
    day_dir = plan_root / "2026-01-08"
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "trading_plan_final.json").write_text("{}", encoding="utf-8")

    out = svc.plan_path_for(
        plan_root=plan_root,
        as_of=svc._parse_iso_date("2026-01-08"),
        trader_type="default",
    )

    assert out.name == "trading_plan_final.json"
