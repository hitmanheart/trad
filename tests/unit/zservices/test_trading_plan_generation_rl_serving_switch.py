"""
文件路径：tests/unit/zservices/test_trading_plan_generation_rl_serving_switch.py
文件名：test_trading_plan_generation_rl_serving_switch.py
文件职责：保护 trader RL 正式主链固定只认 incumbent，避免静默回退到规则主脑。
"""

from __future__ import annotations

import importlib
import pandas as pd


def _build_df() -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=90, freq="B")
    return pd.DataFrame(
        {
            "date": idx,
            "open": [10.0] * len(idx),
            "high": [10.0] * len(idx),
            "low": [10.0] * len(idx),
            "close": [10.0] * len(idx),
            "volume": [1_000_000] * len(idx),
        }
    )


def test_trader_rl_serving_formal_path_bypasses_legacy_rule_prediction(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    snapshot_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot"
    )

    df = _build_df()
    monkeypatch.setattr(svc, "_extract_candidate_symbols_from_stock_selection_snapshot", lambda *args, **kwargs: ["AAA.SZ"])
    monkeypatch.setattr(svc, "_extract_scores_from_stock_selection_snapshot", lambda *args, **kwargs: {"AAA.SZ": 0.9})
    monkeypatch.setattr(svc, "_select_eval_candidates", lambda symbols, *_args, **_kwargs: list(symbols))
    monkeypatch.setattr(svc, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        svc,
        "_predict_trader_decision",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("formal RL mainline must not call legacy rule prediction")),
    )
    monkeypatch.setattr(
        svc,
        "_create_trader_instance",
        lambda **kwargs: (_ for _ in ()).throw(AssertionError("formal RL mainline must not create legacy trader instance")),
    )
    monkeypatch.setattr(
        rl_mod,
        "try_build_trader_signals_from_rl_serving",
        lambda **kwargs: (
            {
                "AAA.SZ": {
                    "target_position": 0.05,
                    "confidence": 0.4,
                    "raw_strength": 0.2,
                    "signal_action": "buy",
                }
            },
            {"reason": "ok", "rl_serving_summary": {"status": "ready", "decision_source": "trader_rl_incumbent_serving"}},
        ),
    )

    cfg = TradingPlanGenerationConfig()
    signals, diag = snapshot_mod._build_trader_signals_from_stock_selection_snapshot(
        snapshot={},
        trader_type="trend",
        as_of_date="2026-04-03",
        cfg=cfg,
        data_manager=object(),
        history_cache={},
        plan_inputs={"default": {"portfolio_context": {}}},
        account_config=None,
    )

    assert list(signals.keys()) == ["AAA.SZ"]
    assert abs(float(signals["AAA.SZ"]["target_position"]) - 0.05) < 1e-9
    assert abs(float(signals["AAA.SZ"]["confidence"]) - 0.4) < 1e-9
    assert str(((diag.get("rl_serving_summary") or {}).get("status")) or "") == "ready"


def test_trader_rl_serving_incumbent_failure_blocks_rule_fallback(monkeypatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )
    snapshot_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_signals_snapshot"
    )

    df = _build_df()
    monkeypatch.setattr(svc, "_extract_candidate_symbols_from_stock_selection_snapshot", lambda *args, **kwargs: ["AAA.SZ"])
    monkeypatch.setattr(svc, "_extract_scores_from_stock_selection_snapshot", lambda *args, **kwargs: {"AAA.SZ": 0.9})
    monkeypatch.setattr(svc, "_select_eval_candidates", lambda symbols, *_args, **_kwargs: list(symbols))
    monkeypatch.setattr(svc, "_try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        rl_mod,
        "try_build_trader_signals_from_rl_serving",
        lambda **kwargs: (
            {},
            {
                "reason": "rl_serving_error",
                "fallback_blocked": True,
                "decision_source": "rl_error",
                "error": "bundle_missing",
                "rl_serving_summary": {"status": "error", "error": "bundle_missing"},
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "trader_intended_target_position_count": 0,
                    "urgency_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        ),
    )

    cfg = TradingPlanGenerationConfig()
    signals, diag = snapshot_mod._build_trader_signals_from_stock_selection_snapshot(
        snapshot={},
        trader_type="trend",
        as_of_date="2026-04-03",
        cfg=cfg,
        data_manager=object(),
        history_cache={},
        plan_inputs={"default": {"portfolio_context": {}}},
        account_config=None,
    )

    assert signals == {}
    assert diag["fallback_blocked"] is True
    assert str(diag["decision_source"]) == "rl_error"
    assert str(diag["error"]) == "bundle_missing"
