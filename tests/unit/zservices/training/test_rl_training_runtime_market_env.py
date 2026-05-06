"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_market_env.py
文件名：test_rl_training_runtime_market_env.py
文件职责：验证 RL 训练侧 market_env 挂接只使用当前 active 模型，避免正式主链出现历史多版本脑裂。
"""

from __future__ import annotations

import pandas as pd


def test_build_market_env_feature_frame_for_symbol_map_prefers_cached_daily_facts(monkeypatch) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    sym_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }
    cached_frame = pd.DataFrame(
        {
            "market_env_model_version_id": ["market_env_v_active_01"] * 4,
            "market_env_confidence": [0.8, 0.8, 0.8, 0.8],
            "market_trend_direction": ["upward", "upward", "upward", "upward"],
            "market_volatility_state": ["low", "low", "low", "low"],
            "market_env_probability_distribution_json": [
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
            ],
        },
        index=pd.to_datetime(["2025-09-01", "2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    load_calls = {"count": 0}

    class _DataManager:
        def load_index_data(self, *args, **kwargs):  # noqa: ANN002, ANN003
            load_calls["count"] += 1
            raise AssertionError("should not hit runtime recompute when cache is ready")

    monkeypatch.setattr(mod, "_resolve_active_market_env_version_id", lambda: "market_env_v_active_01")
    monkeypatch.setattr(
        mod,
        "load_market_env_daily_facts_frame",
        lambda **kwargs: (cached_frame, {"status": "ready", "path": "runtime_data/market_env_daily_facts/mock.csv"}),
    )

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=sym_map,
        data_manager=_DataManager(),
        market_env_service=object(),
        index_symbol="000001.SH",
        lookback_days=120,
    )

    assert not frame.empty
    assert load_calls["count"] == 0
    assert str(diag.get("cache_source") or "") == "market_env_daily_facts"
    assert str(diag.get("model_version_id") or "") == "market_env_v_active_01"


def test_build_market_env_feature_frame_uses_single_active_model_and_records_fallback(monkeypatch) -> None:
    from strategies.ai_traders.trader_stable import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    from zservices.training import rl_training_runtime_market_env as mod

    index_df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2026-01-01", periods=25, freq="D"),
            "close": [100.0 + float(i) for i in range(25)],
        }
    )

    monkeypatch.setattr(
        mod,
        "_resolve_active_market_env_version_id",
        lambda: "market_env_v_active_01",
    )
    monkeypatch.setattr(mod, "_load_market_env_service_for_version", lambda *, version_id, cache: {"version_id": version_id})

    def _fake_predict_market_env_feature_row(*, market_env_service, index_window, timestamp):  # noqa: ANN001
        _ = market_env_service, index_window, timestamp
        return {
            str(name): float(idx + 1)
            for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
        }

    monkeypatch.setattr(mod, "_predict_market_env_feature_row", _fake_predict_market_env_feature_row)

    out, diag = mod._build_market_env_feature_frame(
        index_df=index_df,
        market_env_service=object(),
        lookback_days=20,
    )

    assert int(diag["rows_total"]) == 25
    assert int(diag["active_model_rows"]) == 6
    assert int(diag["fallback_rows"]) == 19
    assert bool(diag["active_model_loaded"]) is True
    assert str(diag["active_model_version_id"]) == "market_env_v_active_01"

    assert str(out.loc[pd.Timestamp("2026-01-21"), "market_env_model_version_id"]) == "market_env_v_active_01"
    assert str(out.loc[pd.Timestamp("2026-01-22"), "market_env_model_version_id"]) == "market_env_v_active_01"
    assert str(out.loc[pd.Timestamp("2026-01-25"), "market_env_model_version_id"]) == "market_env_v_active_01"


def test_resolve_active_market_env_version_id_returns_registry_current_version(monkeypatch) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    class _CurrentVersion:
        version_id = "market_env_v_active_02"
        tags = ["market_env", "index_only"]

    class _Registry:
        def __init__(self, *_args, **_kwargs):
            pass

        def get_current_version(self, _model_type):  # noqa: ANN001
            return _CurrentVersion()

    monkeypatch.setattr("zservices.market_env.model_management.ModelRegistry", _Registry)

    version_id = mod._resolve_active_market_env_version_id()
    assert version_id == "market_env_v_active_02"
