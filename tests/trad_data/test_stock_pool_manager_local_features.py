"""路径：tests/trad_data/test_stock_pool_manager_local_features.py
文件：test_stock_pool_manager_local_features.py
职责：回归测试：Universe 过滤应优先复用本地快照派生字段，且缺字段/缺能力时可自适应跳过并可观测。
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


def test_universe_filter_uses_local_features_and_keeps_nans() -> None:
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
            # 000003 < 12，应被剔除；None 视为未知保留
            "float_mv_billion": [20.0, 5.0, None],
        }
    )

    def _fake_compute_local_market_features(*, symbols: list[str], **kwargs):  # noqa: ANN001
        _ = kwargs
        return feats[feats["symbol"].astype(str).isin([str(s) for s in symbols])].copy()

    with patch.object(spm, "_compute_local_market_features", side_effect=_fake_compute_local_market_features):
        filtered, report = spm.filter_junk_stocks_with_report(stocks)

    assert isinstance(filtered, pd.DataFrame)
    assert not filtered.empty
    assert set(filtered["symbol"].astype(str).tolist()) == {"000001.SZ", "000005.SZ"}
    for col in ("avg_amount_60d", "close_latest", "float_mv_billion"):
        assert col in filtered.columns

    assert isinstance(report, list)
    assert any(isinstance(x, dict) and x.get("step") == "local_market_features" for x in report)


def test_universe_filter_skips_local_features_when_unavailable() -> None:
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
        filtered, report = spm.filter_junk_stocks_with_report(stocks)

    assert isinstance(filtered, pd.DataFrame)
    assert set(filtered["symbol"].astype(str).tolist()) == {"000001.SZ"}

    assert isinstance(report, list)
    lm = [x for x in report if isinstance(x, dict) and x.get("step") == "local_market_features"]
    assert lm, "report should include local_market_features step"
    assert any((not bool(x.get("executed"))) or x.get("skip_reason") or x.get("error") for x in lm)
