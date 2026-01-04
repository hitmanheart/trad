"""路径：tests/trad_data/test_stock_pool_manager_local_features.py
文件：test_stock_pool_manager_local_features.py
职责：回归测试：完整模式股票池应优先使用本地快照派生字段，避免逐 symbol 外部请求。
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd


def _make_spm(stock_pool_config: dict) -> object:
    from trad_data.stock_pool_manager import StockPoolManager

    data_cache = MagicMock()
    data_cache.get.return_value = None

    # 测试中禁止启动后台重试调度器，避免引入线程/定时任务噪音。
    with patch.object(StockPoolManager, "start_auto_retry", lambda self: None):
        spm = StockPoolManager(config_manager={"stock_pool": stock_pool_config}, data_cache=data_cache)
        spm.initialize()
        return spm


def test_full_mode_filters_use_local_features_and_keep_nans() -> None:
    stock_pool_cfg = {
        "st_threshold": True,
        "loss_threshold": 2,
        "float_cap_threshold": 12,
        "avg_volume_threshold": 5000,
        "price_threshold": 1,
        "delisting_risk": True,
        "update_frequency": 30,
    }
    spm = _make_spm(stock_pool_cfg)

    stocks = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "000005.SZ"],
            "name": ["正常", "*ST坏", "正常", "正常", "正常"],
            "delist_date": [None, None, None, "2025-01-01", None],
        }
    )

    feats = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000003.SZ", "000005.SZ"],
            "avg_amount_60d": [6000.0, 6000.0, None],
            "close_latest": [10.0, 10.0, None],
            "return_20d": [0.1, 0.1, None],
            "volatility_20d": [0.2, 0.2, None],
            "float_mv_billion": [20.0, 5.0, None],  # 000003 < 12，应被剔除；None 视为未知保留
        }
    )

    def _fake_compute_local_market_features(*, symbols: list[str], **kwargs):  # noqa: ANN001
        return feats[feats["symbol"].astype(str).isin([str(s) for s in symbols])].copy()

    with patch.object(spm, "_compute_local_market_features", side_effect=_fake_compute_local_market_features):
        df = spm.filter_junk_stocks(stocks, lightweight=False)

    assert isinstance(df, pd.DataFrame)
    assert not df.empty
    assert set(df["symbol"].astype(str).tolist()) == {"000001.SZ", "000005.SZ"}
    for col in ("avg_amount_60d", "close_latest", "float_mv_billion"):
        assert col in df.columns


def test_lightweight_mode_does_not_require_local_features() -> None:
    stock_pool_cfg = {
        "st_threshold": True,
        "loss_threshold": 2,
        "float_cap_threshold": 12,
        "avg_volume_threshold": 5000,
        "price_threshold": 1,
        "delisting_risk": True,
        "update_frequency": 30,
    }
    spm = _make_spm(stock_pool_cfg)

    stocks = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "name": ["正常", "*ST坏"],
            "delist_date": [None, None],
        }
    )

    with patch.object(spm, "_compute_local_market_features", side_effect=AssertionError("should not be called")):
        df = spm.filter_junk_stocks(stocks, lightweight=True)

    assert set(df["symbol"].astype(str).tolist()) == {"000001.SZ"}


def test_get_stock_pool_does_not_mix_full_and_lightweight_modes() -> None:
    stock_pool_cfg = {
        "st_threshold": True,
        "loss_threshold": 2,
        "float_cap_threshold": 12,
        "avg_volume_threshold": 5000,
        "price_threshold": 1,
        "delisting_risk": True,
        "update_frequency": 30,
    }
    spm = _make_spm(stock_pool_cfg)

    base = pd.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ"],
            "name": ["正常", "正常"],
        }
    )

    def _fake_get_all_stocks():  # noqa: ANN001
        return base.copy()

    def _fake_filter_junk_stocks(stocks: pd.DataFrame, *, lightweight: bool = True):  # noqa: ANN001
        if lightweight:
            out = stocks.copy()
            out["mode"] = "light"
            return out.loc[:, ["symbol", "mode"]]
        out = stocks.copy()
        out["mode"] = "full"
        out["float_mv_billion"] = 20.0
        return out.loc[:, ["symbol", "mode", "float_mv_billion"]]

    with patch.object(spm, "get_all_stocks", side_effect=_fake_get_all_stocks), patch.object(
        spm,
        "filter_junk_stocks",
        side_effect=_fake_filter_junk_stocks,
    ):
        df_full = spm.get_stock_pool(lightweight=False)
        assert set(df_full["mode"].tolist()) == {"full"}
        assert "float_mv_billion" in df_full.columns

        df_light = spm.get_stock_pool(lightweight=True)
        assert set(df_light["mode"].tolist()) == {"light"}
        assert "float_mv_billion" not in df_light.columns

        df_full_2 = spm.get_stock_pool(lightweight=False)
        assert set(df_full_2["mode"].tolist()) == {"full"}
