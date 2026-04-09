"""文件路径：tests/unit/zservices/test_trader_prediction_adapter.py
文件名：test_trader_prediction_adapter.py
主要功能/职责：回归测试：production 计划生成的 trader 预测适配器必须 long-only 且确定性。
"""

from __future__ import annotations

import pandas as pd

from zservices.trading.trading_plan_generation_service import _predict_trader_decision, _try_load_local_ohlcv


class _DummyIntTrader:
    def __init__(self, action: int, position_size: float = 0.12):
        self._action = int(action)
        self.position_size = float(position_size)

    def generate_signals(self, data: pd.DataFrame):  # noqa: ANN001
        _ = data
        return self._action


def test_predict_adapter_long_only_for_int_actions() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})

    out_buy = _predict_trader_decision(trader=_DummyIntTrader(1, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_buy["action"] == "buy"
    assert out_buy["position"] == 0.12
    assert 0.0 <= float(out_buy["confidence"]) <= 1.0

    out_neg = _predict_trader_decision(trader=_DummyIntTrader(-1, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_neg["action"] == "hold"
    assert out_neg["position"] == 0.0
    assert 0.0 <= float(out_neg["confidence"]) <= 1.0

    out_zero = _predict_trader_decision(trader=_DummyIntTrader(0, 0.12), trader_type="opportunistic", ohlcv=df)
    assert out_zero["action"] == "hold"
    assert out_zero["position"] == 0.0


def test_predict_adapter_is_deterministic_for_same_input() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyIntTrader(1, 0.08)

    a = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=df)
    b = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=df)
    assert a == b


def test_opportunistic_trader_position_size_used_by_adapter() -> None:
    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

    inc = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    dec = pd.DataFrame({"close": [1.0, 0.99, 0.98]})

    trader = OpportunisticTrader({"position_size": 0.1})

    out_inc = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=inc)
    assert out_inc["action"] in {"buy", "hold"}
    if out_inc["action"] == "buy":
        assert out_inc["position"] == 0.1

    out_dec = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=dec)
    assert out_dec["action"] == "hold"
    assert out_dec["position"] == 0.0


class _DummyDictTrader:
    def __init__(self, payload: dict[str, object]):
        self._payload = dict(payload)

    def generate_signals(self, data: pd.DataFrame):  # noqa: ANN001
        _ = data
        return dict(self._payload)


class _DummyLearningHookTrader(_DummyDictTrader):
    def __init__(self, payload: dict[str, object], learning_fields: dict[str, object]):
        super().__init__(payload)
        self._learning_fields = dict(learning_fields)

    def generate_learning_fields(self, ohlcv: pd.DataFrame, prediction: dict[str, object]):  # noqa: ANN001
        _ = (ohlcv, prediction)
        return dict(self._learning_fields)


class _DummyContextTrader:
    def __init__(self):
        self.seen_portfolio_context = None

    def generate_signals(self, data: pd.DataFrame, **kwargs):  # noqa: ANN001
        _ = data
        self.seen_portfolio_context = kwargs.get("portfolio_context")
        return {"action": "buy", "position": 0.2, "confidence": 0.8}


class _DummyLearningHookContextTrader(_DummyDictTrader):
    def __init__(self, payload: dict[str, object]):
        super().__init__(payload)
        self.seen_portfolio_context = None

    def generate_learning_fields(self, ohlcv: pd.DataFrame, prediction: dict[str, object], portfolio_context=None):  # noqa: ANN001
        _ = (ohlcv, prediction)
        self.seen_portfolio_context = portfolio_context
        market_env = portfolio_context.get("market_env_snapshot") if isinstance(portfolio_context, dict) else {}
        return {
            "technical_feature_snapshot": {
                "feature_version": "technical_feature_snapshot_v1",
                "market_environment": str((market_env or {}).get("environment") or ""),
            }
        }


class _DummyLegacyContextlessTrader:
    def generate_signals(self, data: pd.DataFrame):  # noqa: ANN001
        _ = data
        return {"action": "buy", "position": 0.11, "confidence": 0.61}


def test_predict_adapter_passes_through_optional_learning_fields() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyDictTrader(
        {
            "action": "buy",
            "position": 0.15,
            "confidence": 0.7,
            "trader_intended_target_position": 0.23,
            "urgency": 1.2,
            "training_run_id": "rl_stable_demo_001",
            "training_manifest_path": "runtime_data/training_runs/rl_stable_demo_001/manifest.json",
        }
    )

    out = _predict_trader_decision(trader=trader, trader_type="stable", ohlcv=df)
    assert out["action"] == "buy"
    assert abs(float(out["position"]) - 0.15) < 1e-9
    assert abs(float(out["confidence"]) - 0.7) < 1e-9
    assert abs(float(out["trader_intended_target_position"]) - 0.23) < 1e-9
    assert abs(float(out["urgency"]) - 1.0) < 1e-9
    assert out["training_run_id"] == "rl_stable_demo_001"
    assert out["training_manifest_path"].endswith("manifest.json")
    assert "technical_feature_snapshot" not in out


def test_predict_adapter_merges_learning_fields_from_optional_hook() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyLearningHookTrader(
        {
            "action": "buy",
            "position": 0.12,
            "confidence": 0.65,
        },
        {
            "trader_intended_target_position": 0.31,
            "urgency": 1.7,
            "training_run_id": "rl_stable_shadow_001",
            "training_manifest_path": "runtime_data/training_runs/rl_stable_shadow_001/manifest.json",
            "technical_feature_snapshot": {"feature_version": "technical_feature_snapshot_v1", "ma5": 1.01},
        },
    )

    out = _predict_trader_decision(trader=trader, trader_type="stable", ohlcv=df)
    assert out["action"] == "buy"
    assert abs(float(out["position"]) - 0.12) < 1e-9
    assert abs(float(out["confidence"]) - 0.65) < 1e-9
    assert abs(float(out["trader_intended_target_position"]) - 0.31) < 1e-9
    assert abs(float(out["urgency"]) - 1.0) < 1e-9
    assert out["training_run_id"] == "rl_stable_shadow_001"
    assert out["training_manifest_path"].endswith("manifest.json")



def test_opportunistic_learning_fields_hook_is_fail_closed_noop() -> None:
    from strategies.ai_traders.trader_opportunistic import OpportunisticTrader

    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = OpportunisticTrader({"position_size": 0.1})

    out = _predict_trader_decision(trader=trader, trader_type="opportunistic", ohlcv=df)
    extra = trader.generate_learning_fields(df, out)

    tech = extra.get("technical_feature_snapshot") if isinstance(extra.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    merged = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(merged.get("feature_version") or "") == "technical_feature_snapshot_v1"


def test_explorer_learning_fields_hook_is_fail_closed_when_no_shadow_artifact() -> None:
    from strategies.ai_traders.trader_explorer import ExplorerTrader

    df = pd.DataFrame(
        {
            "open": [1.0, 1.01, 1.02, 1.03, 1.04, 1.05, 1.06],
            "high": [1.1, 1.11, 1.12, 1.13, 1.14, 1.15, 1.16],
            "low": [0.9, 0.91, 0.92, 0.93, 0.94, 0.95, 0.96],
            "close": [1.0, 1.01, 1.02, 1.03, 1.04, 1.05, 1.06],
            "volume": [1000000, 1000000, 1000000, 1000000, 1000000, 1000000, 1000000],
        }
    )
    trader = ExplorerTrader({"position_size": 0.12})

    out = _predict_trader_decision(trader=trader, trader_type="explorer", ohlcv=df)
    extra = trader.generate_learning_fields(df, out)

    tech = extra.get("technical_feature_snapshot") if isinstance(extra.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert float(tech.get("ma5") or 0.0) > 0.0
    assert "trader_intended_target_position" not in out
    assert "urgency" not in out
    assert "training_run_id" not in out
    assert "training_manifest_path" not in out
    merged = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(merged.get("feature_version") or "") == "technical_feature_snapshot_v1"



def test_predict_adapter_passes_portfolio_context_to_unified_generate_signals() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyContextTrader()
    portfolio_context = {"seat_state_snapshot": {"seats": {"stable": {"status": "active"}}}}

    out = _predict_trader_decision(trader=trader, trader_type="stable", ohlcv=df, portfolio_context=portfolio_context)

    assert out["action"] == "buy"
    assert abs(float(out["position"]) - 0.2) < 1e-9
    assert trader.seen_portfolio_context == portfolio_context


def test_predict_adapter_keeps_legacy_contextless_trader_compatible() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})

    out = _predict_trader_decision(
        trader=_DummyLegacyContextlessTrader(),
        trader_type="trend",
        ohlcv=df,
        portfolio_context={"seat_state_snapshot": {"seats": {"trend": {"status": "active"}}}},
    )

    assert out["action"] == "buy"
    assert abs(float(out["position"]) - 0.11) < 1e-9
    assert abs(float(out["confidence"]) - 0.61) < 1e-9


def test_predict_adapter_passes_portfolio_context_to_learning_fields_hook() -> None:
    df = pd.DataFrame({"close": [1.0, 1.01, 1.02]})
    trader = _DummyLearningHookContextTrader({"action": "buy", "position": 0.18, "confidence": 0.73})
    portfolio_context = {
        "market_env_snapshot": {"status": "success", "environment": "trend_up", "confidence": 0.91}
    }

    out = _predict_trader_decision(trader=trader, trader_type="trend", ohlcv=df, portfolio_context=portfolio_context)

    assert out["action"] == "buy"
    assert trader.seen_portfolio_context == portfolio_context
    tech = out.get("technical_feature_snapshot") if isinstance(out.get("technical_feature_snapshot"), dict) else {}
    assert str(tech.get("feature_version") or "") == "technical_feature_snapshot_v1"
    assert str(tech.get("market_environment") or "") == "trend_up"


class _DummyStockDataManager:
    def __init__(self, df: pd.DataFrame):
        self._df = df

    def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False):  # noqa: ANN001
        _ = (symbol, start_date, end_date, with_indicators)
        return self._df.copy()


def test_try_load_local_ohlcv_best_effort_attaches_sector_features(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame({"close": [10.0, 10.2], "volume": [1000, 1200]}, index=idx)

    class _DummyProvider:
        def __init__(self, udm):
            self._udm = udm

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (self._udm, con_code, member_date)
            out = stock_df.copy()
            out["sector_pct_change"] = [0.01, 0.02]
            out["sector_turnover_rate"] = [3.2, 3.6]
            out["sector_count"] = [5.0, 5.0]
            out["industry_net_amount"] = [100.0, 120.0]
            out["industry_net_amount_rate"] = [0.10, 0.12]
            out["concept_net_amount"] = [80.0, 90.0]
            out["concept_net_amount_rate"] = [0.08, 0.09]
            return out

    monkeypatch.setattr(sector_mod, "SectorFeatureProvider", _DummyProvider)

    out = _try_load_local_ohlcv(
        data_manager=_DummyStockDataManager(raw),
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out is not None
    assert float(out["sector_pct_change"].iloc[-1]) == 0.02
    assert float(out["sector_turnover_rate"].iloc[-1]) == 3.6
    assert float(out["sector_count"].iloc[-1]) == 5.0
    assert float(out["industry_net_amount"].iloc[-1]) == 120.0
    assert float(out["concept_net_amount_rate"].iloc[-1]) == 0.09


def test_try_load_local_ohlcv_keeps_existing_sector_features_without_rebuilding(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame(
        {
            "close": [10.0, 10.2],
            "sector_pct_change": [0.11, 0.12],
            "sector_turnover_rate": [4.1, 4.2],
            "sector_count": [8.0, 8.0],
            "industry_net_amount": [101.0, 102.0],
            "industry_net_amount_rate": [0.11, 0.12],
            "concept_net_amount": [81.0, 82.0],
            "concept_net_amount_rate": [0.07, 0.08],
        },
        index=idx,
    )
    called = {"value": 0}

    class _DummyProvider:
        def __init__(self, udm):
            self._udm = udm

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (self._udm, stock_df, con_code, member_date)
            called["value"] += 1
            return stock_df

    monkeypatch.setattr(sector_mod, "SectorFeatureProvider", _DummyProvider)

    out = _try_load_local_ohlcv(
        data_manager=_DummyStockDataManager(raw),
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out is not None
    assert called["value"] == 0
    assert float(out["sector_pct_change"].iloc[-1]) == 0.12
    assert float(out["sector_turnover_rate"].iloc[-1]) == 4.2
    assert float(out["sector_count"].iloc[-1]) == 8.0
    assert float(out["industry_net_amount"].iloc[-1]) == 102.0
    assert float(out["concept_net_amount_rate"].iloc[-1]) == 0.08


def test_try_load_local_ohlcv_keeps_existing_current_sector_features_without_rebuilding(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame(
        {
            "close": [10.0, 10.2],
            "sector_pct_change": [0.11, 0.12],
            "sector_turnover_rate": [4.1, 4.2],
            "sector_count": [8.0, 8.0],
            "industry_net_amount": [101.0, 102.0],
            "industry_flow_balance_ratio": [0.41, 0.42],
            "industry_net_amount_per_company": [9.1, 9.2],
            "concept_net_amount": [81.0, 82.0],
            "concept_flow_balance_ratio": [0.31, 0.32],
        },
        index=idx,
    )
    called = {"value": 0}

    class _DummyProvider:
        def __init__(self, udm):
            self._udm = udm

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (self._udm, stock_df, con_code, member_date)
            called["value"] += 1
            return stock_df

    monkeypatch.setattr(sector_mod, "SectorFeatureProvider", _DummyProvider)

    out = _try_load_local_ohlcv(
        data_manager=_DummyStockDataManager(raw),
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out is not None
    assert called["value"] == 0
    assert float(out["industry_flow_balance_ratio"].iloc[-1]) == 0.42
    assert float(out["industry_net_amount_per_company"].iloc[-1]) == 9.2
    assert float(out["concept_flow_balance_ratio"].iloc[-1]) == 0.32


def test_try_load_local_ohlcv_rebuilds_when_moneyflow_columns_missing(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame(
        {
            "close": [10.0, 10.2],
            "sector_pct_change": [0.11, 0.12],
            "sector_turnover_rate": [4.1, 4.2],
            "sector_count": [8.0, 8.0],
        },
        index=idx,
    )
    called = {"value": 0}

    class _DummyProvider:
        def __init__(self, udm):
            self._udm = udm

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (self._udm, con_code, member_date)
            called["value"] += 1
            out = stock_df.copy()
            out["sector_pct_change"] = [0.11, 0.12]
            out["sector_turnover_rate"] = [4.1, 4.2]
            out["sector_count"] = [8.0, 8.0]
            out["industry_net_amount"] = [91.0, 92.0]
            out["industry_net_amount_rate"] = [0.21, 0.22]
            out["concept_net_amount"] = [61.0, 62.0]
            out["concept_net_amount_rate"] = [0.05, 0.06]
            return out

    monkeypatch.setattr(sector_mod, "SectorFeatureProvider", _DummyProvider)

    out = _try_load_local_ohlcv(
        data_manager=_DummyStockDataManager(raw),
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out is not None
    assert called["value"] == 1
    assert float(out["industry_net_amount"].iloc[-1]) == 92.0
    assert float(out["concept_net_amount_rate"].iloc[-1]) == 0.06


def test_try_load_local_ohlcv_attaches_cyq_features_best_effort(monkeypatch) -> None:
    import zservices.providers.cyq_feature_provider as cyq_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame({"close": [10.0, 10.2], "volume": [1000, 1200]}, index=idx)

    class _DummyCyqProvider:
        def __init__(self, udm):
            self._udm = udm

        def attach_cyq_features_to_stock_df(self, *, stock_df: pd.DataFrame, symbol: str) -> pd.DataFrame:
            _ = (self._udm, symbol)
            out = stock_df.copy()
            out["cyq_winner_rate"] = [0.61, 0.62]
            out["cyq_cost_50pct"] = [9.8, 9.9]
            out["cyq_cost_band_width"] = [1.2, 1.1]
            out["cyq_price_to_cost50"] = [0.0204, 0.0303]
            return out

    monkeypatch.setattr(cyq_mod, "CyqFeatureProvider", _DummyCyqProvider)

    out = _try_load_local_ohlcv(
        data_manager=_DummyStockDataManager(raw),
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out is not None
    assert float(out["cyq_winner_rate"].iloc[-1]) == 0.62
    assert float(out["cyq_cost_50pct"].iloc[-1]) == 9.9
    assert float(out["cyq_cost_band_width"].iloc[-1]) == 1.1
    assert float(out["cyq_price_to_cost50"].iloc[-1]) == 0.0303
