from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.stock_selection_moe_weekly_compare_service import _replay_for_trading_days


def test_replay_writes_sl_snapshot(tmp_path: Path) -> None:
    def runner(*, as_of_date: str, trader_type: str, mode: str, trace_id: str) -> dict:
        assert mode == "sl"
        return {
            "success": True,
            "as_of_date": as_of_date,
            "trader_type": trader_type,
            "mode": mode,
            "selected_symbols": [f"{trader_type}.X"],
            "scores": [1.0],
            "used_moe": False,
            "diagnostics": {"trace_id": trace_id},
        }

    out_sl = tmp_path / "sl"
    stats = _replay_for_trading_days(
        trading_days=["2025-01-02"],
        trader_types=["stable", "trend"],
        overwrite=False,
        include_moe_shadow=False,
        trace_id="t",
        selection_runner=runner,
        out_sl_dir=out_sl,
        out_moe_shadow_dir=tmp_path / "moe",
        summary_last_path=None,
    )

    assert stats["written"]["sl"] == 1
    path = out_sl / "2025-01-02_stock_selection_by_trader.json"
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    by = payload["stock_selection_by_trader"]
    assert set(by.keys()) == {"stable", "trend"}
    assert by["stable"]["selected_symbols"] == ["stable.X"]


def test_replay_skips_when_snapshot_exists(tmp_path: Path) -> None:
    out_sl = tmp_path / "sl"
    out_sl.mkdir(parents=True, exist_ok=True)
    (out_sl / "2025-01-02_stock_selection_by_trader.json").write_text(
        json.dumps({"as_of_date": "2025-01-02", "stock_selection_by_trader": {"stable": {"selected_symbols": []}}}),
        encoding="utf-8",
    )

    def runner(*, as_of_date: str, trader_type: str, mode: str, trace_id: str) -> dict:
        raise AssertionError("runner should not be called when snapshot exists and overwrite=False")

    stats = _replay_for_trading_days(
        trading_days=["2025-01-02"],
        trader_types=["stable"],
        overwrite=False,
        include_moe_shadow=False,
        trace_id="t",
        selection_runner=runner,
        out_sl_dir=out_sl,
        out_moe_shadow_dir=tmp_path / "moe",
        summary_last_path=None,
    )

    assert stats["skipped"]["sl"] == 1


def test_replay_persists_universe_exclusions_when_provided(tmp_path: Path) -> None:
    def runner(*, as_of_date: str, trader_type: str, mode: str, trace_id: str) -> dict:
        assert mode == "sl"
        return {
            "success": True,
            "as_of_date": as_of_date,
            "trader_type": trader_type,
            "mode": mode,
            "selected_symbols": [f"{trader_type}.X"],
            "scores": [1.0],
            "used_moe": False,
            "diagnostics": {"trace_id": trace_id},
            "universe_size_raw": 10,
            "universe_excluded_not_tradable": 2,
            "universe_exclusions": {"status": "success", "excluded_total": 2, "facts_only": True},
        }

    out_sl = tmp_path / "sl"
    _replay_for_trading_days(
        trading_days=["2025-01-02"],
        trader_types=["stable"],
        overwrite=True,
        include_moe_shadow=False,
        trace_id="t",
        selection_runner=runner,
        out_sl_dir=out_sl,
        out_moe_shadow_dir=tmp_path / "moe",
        summary_last_path=None,
    )

    payload = json.loads((out_sl / "2025-01-02_stock_selection_by_trader.json").read_text(encoding="utf-8"))
    row = payload["stock_selection_by_trader"]["stable"]
    assert int(row["universe_size_raw"]) == 10
    assert int(row["universe_excluded_not_tradable"]) == 2
    assert row["universe_exclusions"]["facts_only"] is True
    # Schema compatibility: replay aggregates per-trader universe_exclusions to top-level.
    ue = payload.get("universe_exclusions") or {}
    assert ue.get("status") == "by_trader"
    assert ue.get("by_trader", {}).get("stable", {}).get("facts_only") is True
