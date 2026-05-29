from __future__ import annotations

import pytest


def test_tradability_snapshot_gate_required_keys_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Unconfigured -> default keys
    monkeypatch.setattr("config.unified_config_v2.get_config_value", lambda _p, _d=None: None)

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    keys = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)
    assert keys == {"stk_limit_snapshot", "suspend_snapshot"}


def test_tradability_snapshot_gate_required_keys_can_be_overridden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda _p, _d=None: ["stk_limit_snapshot"],
    )

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    keys = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)
    assert keys == {"stk_limit_snapshot"}


def test_tradability_snapshot_gate_required_keys_rejects_unknown_keys(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "config.unified_config_v2.get_config_value",
        lambda _p, _d=None: ["unknown_key_123"],
    )

    from zservices.jobs.data_update_scheduler.scheduler_trader_plan_export import (
        _resolve_trade_executability_snapshot_gate_required_keys,
    )
    from zservices.preflight.raw_snapshot_coverage_audit_service import DATASETS_DEFAULT

    with pytest.raises(RuntimeError, match="unknown keys"):
        _ = _resolve_trade_executability_snapshot_gate_required_keys(datasets_default=DATASETS_DEFAULT)
