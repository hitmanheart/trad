"""Regression: trading_plan generation must remain local-SSOT, evidence-driven.

Guarantees:
- `diagnostics.market_env` and `diagnostics.data_freshness` exist (evidence only).
- MarketEnv risk budget suggestion generates governed artifacts (does not overwrite canonical).
- `trade_gate.gate_version_id` exists and defaults to `gate_v0` (facts-only; no behavior change).
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


class _FakeUnifiedDataManager:
    def get_stock_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,  # noqa: FBT001
    ) -> pd.DataFrame:
        _ = (symbol, with_indicators)
        idx = pd.date_range(start=start_date, end=end_date, freq="D")
        close = pd.Series(range(1, len(idx) + 1), index=idx, dtype="float64")
        df = pd.DataFrame(
            {
                "open": close,
                "high": close + 0.1,
                "low": close - 0.1,
                "close": close,
                "volume": 1_000_000.0,
            }
        )
        return df


def test_trading_plan_has_market_env_and_freshness_and_governed_artifact(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    # Force deterministic MarketEnv evidence to trigger governed artifact generation.
    monkeypatch.setattr(
        m,
        "_try_get_market_env_evidence",
        lambda **_kwargs: {"status": "success", "risk_level": "high", "confidence": 0.9},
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

    plan_inputs = {
        "default": {
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
            }
        }
    }

    cfg = m.TradingPlanGenerationConfig(
        max_orders_per_trader=3,
        enable_offline_eval_weights=False,  # avoid filesystem dependence
        candidate_ohlcv_lookback_days=30,
        commission=0.00011,
        slippage=0.00022,
    )
    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = Path(out_dir) / "trading_plan_default.json"
    governed = Path(out_dir) / "trading_plan_governed_default.json"

    assert canonical.exists()
    payload = json.loads(canonical.read_text(encoding="utf-8"))

    pm = payload.get("plan_metadata") or {}
    cm = pm.get("cost_model") or {}
    assert abs(float(cm.get("commission")) - 0.00011) < 1e-12
    assert abs(float(cm.get("slippage")) - 0.00022) < 1e-12
    assert abs(float(cm.get("transaction_cost_rate")) - 0.00033) < 1e-12

    diag = payload.get("diagnostics") or {}
    assert "market_env" in diag
    assert "market_env_trader_suggestion" in diag
    assert "data_freshness" in diag
    assert "position_sizing_preview" in diag
    cv = diag.get("contract_validation") or {}
    assert cv.get("ok") is True
    assert cv.get("issues") == []
    assert (diag.get("market_env") or {}).get("suggested_cap_factor") is not None
    assert str((diag.get("position_sizing_preview") or {}).get("status") or "") in {
        "success",
        "skipped",
    }

    gate = payload.get("trade_gate") or {}
    assert isinstance(gate, dict)
    assert str(gate.get("gate_version_id") or "") == "gate_v0"

    # Since we forced risk_level=high, governed artifact should exist.
    assert governed.exists()
    g = json.loads(governed.read_text(encoding="utf-8"))
    assert (g.get("plan_metadata") or {}).get("governed") is True

    gov = g.get("governance") or {}
    assert isinstance(gov, dict)
    gcv = gov.get("contract_validation") or {}
    assert gcv.get("ok") is True
    assert gcv.get("issues") == []
    assert "position_sizing" in gov
    ps = gov.get("position_sizing") or {}
    assert isinstance(ps, dict)
    assert str(ps.get("status") or "") in {"success", "skipped"}
    # Governance evidence must be structured and replayable (facts-only).
    for k in {
        "constraints",
        "inputs",
        "baseline_target_position_by_symbol",
        "final_target_position_by_symbol",
        "weights_by_symbol",
        "missing_vol_symbols",
    }:
        assert k in ps
    if str(ps.get("status") or "") == "success":
        assert isinstance(ps.get("constraints"), dict)
        assert isinstance(ps.get("baseline_target_position_by_symbol"), dict)
        assert isinstance(ps.get("final_target_position_by_symbol"), dict)
    gcm = (g.get("plan_metadata") or {}).get("cost_model") or {}
    assert abs(float(gcm.get("commission")) - 0.00011) < 1e-12
    assert abs(float(gcm.get("slippage")) - 0.00022) < 1e-12
