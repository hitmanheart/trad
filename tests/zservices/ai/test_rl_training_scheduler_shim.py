from __future__ import annotations


def test_rl_training_scheduler_shim_import_and_returns_false() -> None:
    from zservices.ai.rl_training_scheduler import run_scheduled_training_task

    ok = run_scheduled_training_task(
        trader_type="StableTrader",
        window_days=90,
        trigger_source="pytest",
        extra_metadata={"trace_id": "pytest"},
    )
    assert ok is False
