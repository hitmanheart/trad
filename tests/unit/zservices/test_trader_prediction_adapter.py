"""文件路径：tests/unit/zservices/test_trader_prediction_adapter.py
文件名：test_trader_prediction_adapter.py
主要功能/职责：回归测试本地 OHLCV 装载的 sector/CYQ 特征补齐；旧 trader prediction fallback 已退役。
"""

from __future__ import annotations

import pandas as pd
import pytest

from zservices.trading.trading_plan_generation_service import (
    generate_trading_plan_for_date,
    local_ohlcv_cache_scope,
    try_load_local_ohlcv,
)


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

    out = try_load_local_ohlcv(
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

    out = try_load_local_ohlcv(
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

    out = try_load_local_ohlcv(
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

    out = try_load_local_ohlcv(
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

    out = try_load_local_ohlcv(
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


@local_ohlcv_cache_scope()
def test_try_load_local_ohlcv_reuses_shared_sector_feature_provider(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame({"close": [10.0, 10.2], "volume": [1000, 1200]}, index=idx)
    counts = {"init": 0, "attach": 0}

    class _DummyProvider:
        def __init__(self, udm):
            _ = udm
            counts["init"] += 1

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (stock_df, con_code, member_date)
            counts["attach"] += 1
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

    dm = _DummyStockDataManager(raw)
    out1 = try_load_local_ohlcv(
        data_manager=dm,
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )
    out2 = try_load_local_ohlcv(
        data_manager=dm,
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out1 is not None
    assert out2 is not None
    assert counts["init"] == 1
    assert counts["attach"] == 1
    assert float(out2["sector_pct_change"].iloc[-1]) == 0.02


@local_ohlcv_cache_scope()
def test_try_load_local_ohlcv_reuses_cached_ohlcv_result(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector_mod

    idx = pd.to_datetime(["2026-03-05", "2026-03-06"])
    raw = pd.DataFrame({"close": [10.0, 10.2], "volume": [1000, 1200]}, index=idx)
    counts = {"load": 0, "attach": 0}

    class _DummyStockDataManagerWithCount(_DummyStockDataManager):
        def get_stock_data(self, symbol: str, start_date: str, end_date: str, with_indicators: bool = False):  # noqa: ANN001
            _ = (symbol, start_date, end_date, with_indicators)
            counts["load"] += 1
            return raw.copy()

    class _DummyProvider:
        def __init__(self, udm):
            _ = udm

        def attach_sector_features_to_stock_df(self, *, stock_df: pd.DataFrame, con_code: str, member_date: str | None = None) -> pd.DataFrame:
            _ = (con_code, member_date)
            counts["attach"] += 1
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

    dm = _DummyStockDataManagerWithCount(raw)
    out1 = try_load_local_ohlcv(
        data_manager=dm,
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )
    out2 = try_load_local_ohlcv(
        data_manager=dm,
        symbol="000001.SZ",
        start_date="2026-03-01",
        end_date="2026-03-06",
    )

    assert out1 is not None
    assert out2 is not None
    assert counts["load"] == 1
    assert counts["attach"] == 1


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_local_ohlcv_scope_restores_nested_inputs_and_releases_on_failure(monkeypatch, failure) -> None:
    import zservices.sector.sector_feature_provider as sector

    raw = pd.DataFrame({"close": [10.0]}, index=pd.to_datetime(["2026-03-06"]))
    dm = _DummyStockDataManager(raw)
    class Provider:
        def __init__(self, _manager):
            pass

        def attach_sector_features_to_stock_df(self, *, stock_df, **_kwargs):
            return stock_df.copy()

    monkeypatch.setattr(sector, "SectorFeatureProvider", Provider)

    def read() -> pd.DataFrame:
        out = try_load_local_ohlcv(data_manager=dm, symbol="000001.SZ", start_date="2026-03-01", end_date="2026-03-06")
        assert isinstance(out, pd.DataFrame)
        return out

    with pytest.raises(failure), local_ohlcv_cache_scope():
        first = read()
        first.loc[:, "close"] = 99.0
        raw.loc[:, "close"] = 20.0
        assert float(read()["close"].iloc[0]) == 10.0
        with local_ohlcv_cache_scope():
            assert float(read()["close"].iloc[0]) == 20.0
        assert float(read()["close"].iloc[0]) == 10.0
        raise failure("isolated failure")
    assert float(read()["close"].iloc[0]) == 20.0
    raw.loc[:, "close"] = 30.0
    assert float(read()["close"].iloc[0]) == 30.0


def test_canonical_plan_wrapper_scopes_actual_local_feature_reads(monkeypatch) -> None:
    import zservices.sector.sector_feature_provider as sector
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_generate as generate

    raw = pd.DataFrame({"close": [10.0]}, index=pd.to_datetime(["2026-03-06"]))
    dm = _DummyStockDataManager(raw)
    state = {"sector": 1.0, "providers": 0, "attaches": 0}
    observed: list[tuple[float, float]] = []

    class Provider:
        def __init__(self, _manager):
            state["providers"] += 1
            self.value = state["sector"]

        def attach_sector_features_to_stock_df(self, *, stock_df, **_kwargs):
            state["attaches"] += 1
            out = stock_df.copy()
            out["sector_pct_change"] = self.value
            return out

    def implementation(**_kwargs) -> None:
        for _ in range(2):
            out = try_load_local_ohlcv(data_manager=dm, symbol="000001.SZ", start_date="2026-03-01", end_date="2026-03-06")
            assert isinstance(out, pd.DataFrame)
            observed.append((float(out["close"].iloc[0]), float(out["sector_pct_change"].iloc[0])))

    monkeypatch.setattr(sector, "SectorFeatureProvider", Provider)
    monkeypatch.setattr(generate, "generate_trading_plan_for_date", implementation)
    for close, value in ((10.0, 1.0), (20.0, 2.0)):
        raw.loc[:, "close"] = close
        state["sector"] = value
        generate_trading_plan_for_date(as_of_date="2026-03-06", trader_types=None, account_config=None, output_dir="unused", plan_inputs=None)
    assert observed == [(10.0, 1.0)] * 2 + [(20.0, 2.0)] * 2
    assert state["providers"] == 2
    assert state["attaches"] == 2
    implementation()
    assert state["providers"] == 4
    assert state["attaches"] == 4
