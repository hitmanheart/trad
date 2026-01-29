"""Regression: trading_plan generation must degrade safely on missing local inputs.

Guarantees:
- Missing local index data must not crash plan generation; it must be observable as
  `diagnostics.market_env.status == "skipped"`.
- Missing offline evaluation SSOT must not change semantics; it must be observable as
  `diagnostics.arbitration_weights.reason == "offline_eval_missing"`.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd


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


def test_missing_index_data_records_market_env_skipped(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())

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

    canonical = Path(out_dir) / "trading_plan_default.json"
    governed = Path(out_dir) / "trading_plan_governed_default.json"
    assert canonical.exists()
    assert not governed.exists()

    payload = json.loads(canonical.read_text(encoding="utf-8"))
    diag = payload.get("diagnostics") or {}
    me = diag.get("market_env") or {}
    assert str(me.get("status") or "") == "skipped"
    assert str(me.get("reason") or "") == "index_data_missing"

    ms = diag.get("market_env_trader_suggestion") or {}
    assert str(ms.get("status") or "") == "skipped"
    assert str(ms.get("reason") or "") == "index_data_missing"


def test_missing_offline_eval_report_is_observable(tmp_path, monkeypatch) -> None:
    from zservices.trading import trading_plan_generation_service as m
    import zinfra.persistence.unified_data_manager as udm

    monkeypatch.setattr(udm, "get_local_unified_data_manager", lambda *a, **k: _FakeUnifiedDataManagerIndexMissing())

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

    canonical = Path(out_dir) / "trading_plan_default.json"
    assert canonical.exists()
    payload = json.loads(canonical.read_text(encoding="utf-8"))
    diag = payload.get("diagnostics") or {}
    aw = diag.get("arbitration_weights") or {}
    assert aw.get("enabled") is True
    assert str(aw.get("reason") or "") == "offline_eval_missing"
