from __future__ import annotations

import json
from pathlib import Path

from zservices.trading.trading_plan_generation_service import generate_trading_plan_for_date


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    snapshot = {"stock_selection_by_trader": {}}
    for trader_type, (symbols, scores) in by_trader.items():
        snapshot["stock_selection_by_trader"][trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


def test_default_team_plan_uses_fused_signals_and_is_long_only(tmp_path: Path) -> None:
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL", "MSFT", "NVDA"], [0.9, 0.2, 0.1]),
            "trend": (["AAPL", "TSLA", "META"], [0.7, 0.8, 0.05]),
        },
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_default.json"
    assert plan_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    assert (full_plan.get("plan_metadata") or {}).get("trader_type") == "default"

    signals = full_plan.get("signals") or []
    assert isinstance(signals, list)
    # Evidence fields should exist for the fused default plan.
    for row in signals:
        assert float(row.get("target_position") or 0.0) >= 0.0
        assert "source_traders" in row
        assert "team_score" in row
        assert "rank_reason" in row

    # Sanity: highest-score symbols should appear in fused signals.
    symbols = {str(r.get("symbol")) for r in signals}
    assert "AAPL" in symbols
    assert "TSLA" in symbols
