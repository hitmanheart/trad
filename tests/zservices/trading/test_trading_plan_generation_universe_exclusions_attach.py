from __future__ import annotations


def _excluded_total(plan_diagnostics: dict[str, object]) -> object:
    exclusions = plan_diagnostics.get("universe_exclusions")
    assert isinstance(exclusions, dict)
    return exclusions.get("excluded_total")


def testattach_snapshot_universe_exclusions_to_plan_diagnostics_sets_default() -> None:
    from zservices.trading.trading_plan_generation_service import (
        attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={},
        snapshot_universe_exclusions={"status": "success", "excluded_total": 2, "facts_only": True},
    )
    assert _excluded_total(out) == 2


def testattach_snapshot_universe_exclusions_to_plan_diagnostics_does_not_override() -> None:
    from zservices.trading.trading_plan_generation_service import (
        attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={"universe_exclusions": {"status": "success", "excluded_total": 9}},
        snapshot_universe_exclusions={"status": "success", "excluded_total": 2},
    )
    assert _excluded_total(out) == 9


def testattach_snapshot_universe_exclusions_to_plan_diagnostics_skips_on_none() -> None:
    from zservices.trading.trading_plan_generation_service import (
        attach_snapshot_universe_exclusions_to_plan_diagnostics,
    )

    out = attach_snapshot_universe_exclusions_to_plan_diagnostics(
        plan_diagnostics={"x": 1},
        snapshot_universe_exclusions=None,
    )
    assert "universe_exclusions" not in out
