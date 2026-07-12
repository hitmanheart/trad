# tests/zservices/trading/test_paper_risk_management_promotion_service.py

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _paper_last_stub(*, run_id: str, window_end: str, max_drawdown: float, portfolio_days: int) -> dict[str, object]:
    # Keep the shape aligned with runtime_data/paper_trading_last.json.
    portfolio_history = [{"portfolio_value": 100000.0 + float(i)} for i in range(int(portfolio_days) + 1)]
    return {
        "run_id": str(run_id),
        "generated_at": "2026-01-01T00:00:00Z",
        "status": "ok",
        "window_end": str(window_end),
        "result": {
            "metrics_basic": {
                "success": True,
                "max_drawdown": float(max_drawdown),
                "sharpe_ratio": 0.5,
                "total_return": 0.02,
            },
            "portfolio_history": portfolio_history,
            "facts_only": True,
        },
        "facts_only": True,
    }


def _as_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {key: item for key, item in value.items() if isinstance(key, str)}


def test_paper_risk_management_promotion_applies_and_writes_active_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("config/system/paper_risk_management_promotion_config.json"),
        {
            "schema_version": 1,
            "enabled": True,
            "min_portfolio_days": 20,
            "dd_mid_abs": 0.10,
            "dd_high_abs": 0.15,
            "max_position_size_cap_mid": 0.10,
            "max_position_size_cap_high": 0.08,
        },
    )
    _write_json(
        Path("runtime_data/paper_trading_last.json"),
        _paper_last_stub(run_id="paper_run_1", window_end="2026-02-07", max_drawdown=-0.20, portfolio_days=60),
    )

    # Step-2 strong process: must ack before paper_active overrides can be applied.
    from zservices.governance.manual_review_ack_service import acknowledge
    from zservices.governance.manual_review_item_ids import (
        paper_risk_management_promotion_item_id,
    )

    assert acknowledge(
        item_id=paper_risk_management_promotion_item_id(window_end="2026-02-07"),
        note="test_ack",
        source="pytest",
    )

    from zservices.trading.paper_risk_management_promotion_service import (
        ACTIVE_OVERRIDE_PATH,
        STATE_LAST_PATH,
        maybe_apply_paper_risk_management_promotion,
    )

    out = maybe_apply_paper_risk_management_promotion(
        write=True,
        base_params={"max_position_size": 0.30},
    )
    assert out.get("status") == "applied"
    assert ACTIVE_OVERRIDE_PATH.exists()
    assert STATE_LAST_PATH.exists()

    active = json.loads(ACTIVE_OVERRIDE_PATH.read_text(encoding="utf-8"))
    assert isinstance(active, dict)
    assert str(active.get("scope") or "") == "paper_only"
    params = active.get("params")
    assert isinstance(params, dict)
    max_position_size = params.get("max_position_size")
    assert isinstance(max_position_size, int | float | str)
    assert float(max_position_size) == pytest.approx(0.08)


def test_paper_risk_management_promotion_requires_manual_ack_before_apply(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(Path("config/system/paper_risk_management_promotion_config.json"), {"enabled": True, "min_portfolio_days": 20})
    _write_json(
        Path("runtime_data/paper_trading_last.json"),
        _paper_last_stub(run_id="paper_run_ack", window_end="2026-02-07", max_drawdown=-0.20, portfolio_days=60),
    )

    from zservices.trading.paper_risk_management_promotion_service import (
        ACTIVE_OVERRIDE_PATH,
        STATE_LAST_PATH,
        maybe_apply_paper_risk_management_promotion,
    )

    out = maybe_apply_paper_risk_management_promotion(write=True, base_params={"max_position_size": 0.30})
    assert out.get("status") == "pending_review"
    decision = _as_object_dict(out.get("decision"))
    assert decision.get("reason") == "awaiting_manual_ack"
    assert STATE_LAST_PATH.exists()
    assert not ACTIVE_OVERRIDE_PATH.exists()


def test_paper_risk_management_promotion_skips_when_portfolio_days_insufficient(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(Path("config/system/paper_risk_management_promotion_config.json"), {"enabled": True, "min_portfolio_days": 20})
    _write_json(
        Path("runtime_data/paper_trading_last.json"),
        _paper_last_stub(run_id="paper_run_2", window_end="2026-02-07", max_drawdown=-0.05, portfolio_days=5),
    )

    from zservices.trading.paper_risk_management_promotion_service import (
        ACTIVE_OVERRIDE_PATH,
        STATE_LAST_PATH,
        maybe_apply_paper_risk_management_promotion,
    )

    out = maybe_apply_paper_risk_management_promotion(write=True, base_params={"max_position_size": 0.30})
    assert out.get("status") == "skipped"
    decision = _as_object_dict(out.get("decision"))
    assert decision.get("reason") == "insufficient_portfolio_days"
    assert STATE_LAST_PATH.exists()
    assert not ACTIVE_OVERRIDE_PATH.exists()


def test_paper_risk_management_promotion_is_idempotent_for_same_paper_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(Path("config/system/paper_risk_management_promotion_config.json"), {"enabled": True, "min_portfolio_days": 20})
    _write_json(
        Path("runtime_data/paper_trading_last.json"),
        _paper_last_stub(run_id="paper_run_3", window_end="2026-02-07", max_drawdown=-0.05, portfolio_days=60),
    )

    from zservices.governance.manual_review_ack_service import acknowledge
    from zservices.governance.manual_review_item_ids import (
        paper_risk_management_promotion_item_id,
    )

    assert acknowledge(
        item_id=paper_risk_management_promotion_item_id(window_end="2026-02-07"),
        note="test_ack",
        source="pytest",
    )

    from zservices.trading.paper_risk_management_promotion_service import maybe_apply_paper_risk_management_promotion

    out1 = maybe_apply_paper_risk_management_promotion(write=True, base_params={"max_position_size": 0.30})
    assert out1.get("status") == "applied"

    out2 = maybe_apply_paper_risk_management_promotion(write=True, base_params={"max_position_size": 0.30})
    assert out2.get("status") == "skipped"
    decision = _as_object_dict(out2.get("decision"))
    assert decision.get("reason") == "already_applied_for_paper_run"
