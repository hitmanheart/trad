from __future__ import annotations


def test_attach_snapshot_universe_exclusions_to_plan_diagnostics_sets_default() -> None:
    from zservices.trading.trading_plan_generation_service import (
        _attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = _attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={},
        snapshot_universe_exclusions={"status": "success", "excluded_total": 2, "facts_only": True},
    )
    assert out["universe_exclusions"]["excluded_total"] == 2


def test_attach_snapshot_universe_exclusions_to_plan_diagnostics_does_not_override() -> None:
    from zservices.trading.trading_plan_generation_service import (
        _attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = _attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={"universe_exclusions": {"status": "success", "excluded_total": 9}},
        snapshot_universe_exclusions={"status": "success", "excluded_total": 2},
    )
    assert out["universe_exclusions"]["excluded_total"] == 9


def test_attach_snapshot_universe_exclusions_to_plan_diagnostics_skips_on_none() -> None:
    from zservices.trading.trading_plan_generation_service import (
        _attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = _attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={"x": 1},
        snapshot_universe_exclusions=None,
    )
    assert "universe_exclusions" not in out
