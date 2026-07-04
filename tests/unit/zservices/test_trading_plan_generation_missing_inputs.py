"""Regression: trading_plan generation must degrade safely on missing local inputs.

Guarantees:
- Missing local index data must not crash plan generation; diagnostics must stay observable.
  If runtime MarketEnv facts cache is available, `diagnostics.market_env` may still be `success`;
  otherwise it should degrade to `skipped/index_data_missing`.
- Missing offline evaluation SSOT must not change semantics; it must be observable as
  `diagnostics.arbitration_weights.reason == "offline_eval_missing"`.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

import pandas as pd
import pytest

from zservices.trading.trading_plan_generation_shared import FORMAL_FINAL_PLAN_FILE


class _FakeUnifiedDataManagerIndexMissing:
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
        return pd.DataFrame(
            {
                "open": close,
                "high": close + 0.1,
                "low": close - 0.1,
                "close": close,
                "volume": 1_000_000.0,
            }
        )

    def load_index_data(
        self,
        symbol: str,
        start_date: str,
        end_date: str,
        with_indicators: bool = False,  # noqa: FBT001
    ) -> pd.DataFrame:
        _ = (symbol, start_date, end_date, with_indicators)
        return pd.DataFrame()


def _write_snapshot(tmp_path: Path) -> Path:
    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
            "trend": {"selected_symbols": ["000002.SZ"], "scores": [1.0]},
            "opportunistic": {"selected_symbols": ["000003.SZ"], "scores": [1.0]},
            "explorer": {"selected_symbols": ["000004.SZ"], "scores": [1.0]},
        }
    }
    p = tmp_path / "snapshot.json"
    p.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def _install_fake_rl_serving(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as tpg

    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    df = pd.DataFrame({"close": pd.Series(range(1, 81), dtype="float64"), "volume": 1000.0})

    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(tpg, "try_load_local_ohlcv", lambda **kwargs: df)

    def _fake_rl_serving(**kwargs):  # noqa: ANN001
        trader_type = str(kwargs.get("trader_type") or "")
        symbol = str((kwargs.get("ranked_symbols") or ["000001.SZ"])[0] or "000001.SZ")
        return (
            {
                symbol: {
                    "target_position": 0.10,
                    "signal_strength": 0.70,
                    "confidence": 0.82,
                    "policy_entry_score": 0.82,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "source_traders": [trader_type],
                    "owner_trader": trader_type,
                    "seat_id": trader_type,
                    "raw_strength": 0.70,
                    "selection_score": 0.90,
                    "selection_score_raw": 0.90,
                    "effective_selection_score": 0.90,
                    "rank_reason": "rl_incumbent_target_position",
                    "signal_action": "buy",
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "reasoning": f"{trader_type}_rl_buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 80000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.10,
                    "local_urgency_before_rebalance_scheduler": 0.90,
                    "local_urgency_source": "rl_target_gap_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "local_intended_target_position_before_position_sizing": 0.10,
                    "training_run_id": f"rl_{trader_type}_001",
                    "training_manifest_path": f"runtime_data/training_runs/rl_{trader_type}_001/manifest.json",
                    "rl_manifest_path": f"runtime_data/training_runs/rl_{trader_type}_001/manifest.json",
                    "rl_artifact_id": f"artifact-{trader_type}-001",
                }
            },
            {
                "reason": "ok",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": f"artifact-{trader_type}-001",
                },
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "local_intended_target_position_before_position_sizing_count": 0,
                    "local_urgency_before_rebalance_scheduler_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        )

    monkeypatch.setattr(rl_mod, "try_build_trader_signals_from_rl_serving", _fake_rl_serving)


def test_missing_index_data_records_market_env_skipped(tmp_path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())
    _install_fake_rl_serving(monkeypatch)

    snapshot_path = _write_snapshot(tmp_path)
    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
    )

    m.generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    canonical = Path(out_dir) / FORMAL_FINAL_PLAN_FILE
    governed = Path(out_dir) / "trading_plan_governed_final.json"
    legacy_governed = Path(out_dir) / "trading_plan_governed_default.json"
    assert canonical.exists()
    assert not governed.exists()
    assert not legacy_governed.exists()

    payload = json.loads(canonical.read_text(encoding="utf-8"))
    diag = payload.get("diagnostics") or {}
    me = diag.get("market_env") or {}
    me_status = str(me.get("status") or "")
    assert me_status in {"success", "skipped"}
    if me_status == "success":
        assert str(me.get("source") or "") in {"market_env_daily_facts", "recomputed_runtime"}
    else:
        assert str(me.get("reason") or "") == "index_data_missing"

    ms = diag.get("market_env_trader_suggestion") or {}
    ms_status = str(ms.get("status") or "")
    assert ms_status in {"success", "skipped"}
    if ms_status == "success":
        assert isinstance(ms.get("suggestions"), dict)
    else:
        assert str(ms.get("reason") or "") == "index_data_missing"


def test_missing_offline_eval_report_is_observable(tmp_path, monkeypatch) -> None:
    import zinfra.persistence.unified_data_manager as udm
    from zservices.trading import trading_plan_generation_service as m

    monkeypatch.setattr(udm, "get_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())
    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())
    _install_fake_rl_serving(monkeypatch)

    snapshot_path = _write_snapshot(tmp_path)
    plan_inputs = {
        "default": {
            "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}}
        }
    }

    missing_report = tmp_path / "offline_eval_missing.json"
    cfg = m.TradingPlanGenerationConfig(
        enable_offline_eval_weights=True,
        offline_eval_report_path=str(missing_report),
        offline_eval_horizon=60,
        candidate_ohlcv_lookback_days=30,
        enable_local_market_data_preflight=False,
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

    canonical = Path(out_dir) / FORMAL_FINAL_PLAN_FILE
    assert canonical.exists()
    payload = json.loads(canonical.read_text(encoding="utf-8"))
    diag = payload.get("diagnostics") or {}
    aw = diag.get("arbitration_weights") or {}
    assert aw.get("enabled") is True
    assert str(aw.get("reason") or "") == "offline_eval_missing"
    assert str(aw.get("mode") or "") == "equal_weight_fallback"
    assert aw.get("weights") == {
        "stable": 0.25,
        "trend": 0.25,
        "opportunistic": 0.25,
        "explorer": 0.25,
    }
    fallback = aw.get("fallback") or {}
    assert fallback.get("applied") is True
    assert fallback.get("type") == "equal_weight"
    assert str(diag.get("reason") or "") != "arbitration_weights_blocked"
