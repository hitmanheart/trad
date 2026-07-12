"""
文件路径：tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v3.py
文件名：test_stock_selection_lgbm_ranker_ssot_dataset_service_v3.py
文件职责：
- 端到端最小化验证：SSOT dataset service 在 v3 特征集下能从“按日快照”构建截面分组；
- 覆盖：fundamental/industry/margin 的 join + v3 feature_cols 对齐；
- 不依赖真实本地数据（避免测试与开发机数据耦合）。
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_ndarray(value: object) -> np.ndarray:
    assert isinstance(value, np.ndarray)
    return value


def test_iter_ssot_cross_section_ranker_groups_v3_builds_features(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    # --- build a minimal fake SSOT raw root ---
    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]

    # 70 "trading" days (enough for v2 rolling windows + lookahead)
    dates = pd.date_range("2025-01-01", periods=70, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        # stock_daily snapshot
        df_day = pd.DataFrame(
            [
                {
                    "trade_date": int(ymd),
                    "symbol": sym,
                    "open": 10.0 + i * 0.01,
                    "high": 10.1 + i * 0.01,
                    "low": 9.9 + i * 0.01,
                    "close": 10.0 + i * 0.01,
                    "volume": 1000.0 + (i % 5) * 10.0,
                    "amount": 0.0,
                }
                for sym in symbols
            ]
        )
        _write_csv(daily_dir / f"{ymd}_stock_daily.csv", df_day)

        # fundamental snapshot (daily_basic subset)
        df_f = pd.DataFrame(
            [
                {
                    "ts_code": sym,
                    "pe_ttm": 10.0,
                    "pb": 1.2,
                    "ps_ttm": 2.3,
                    "dv_ttm": 0.5,
                    "total_mv": 1000.0,
                    "circ_mv": 100.0,
                    "turnover_rate_f": 3.0,
                }
                for sym in symbols
            ]
        )
        _write_csv(fundamental_dir / f"{ymd}_fundamental.csv", df_f)

        # margin snapshot
        df_m = pd.DataFrame(
            [
                {
                    "symbol": sym,
                    "margin_balance": 10.0,
                    # increasing so margin_buy_chg_5d is finite
                    "margin_buy": 100.0 + float(i),
                }
                for sym in symbols
            ]
        )
        _write_csv(margin_dir / f"{ymd}_margin.csv", df_m)

    # stock_basic snapshot (global_versioned)
    df_b = pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols])
    _write_csv(basic_dir / "stock_basic_20250101.csv", df_b)

    # --- patch SSOT path resolvers to point to tmp raw root ---
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v3",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "ps_ttm",
            "dv_ttm",
            "turnover_rate_f",
            "total_mv_log",
            "circ_mv_log",
            "industry_code",
            "margin_balance_ratio",
            "margin_buy_chg_5d",
        ),
        # keep all in train split
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    it, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
    )

    assert bool(stats.get("success", True)) is True
    assert isinstance(stats.get("industry_code_map"), dict)
    config = _require_mapping(stats.get("config"))
    assert str(config.get("label_family") or "") == "controlled_offensive_v1"

    g = next(iter(it))
    X = _require_ndarray(g["X"])
    assert isinstance(X, np.ndarray)
    assert X.shape[1] == len(cfg.feature_cols)

    # fundamental + industry + margin features should be present and finite for this synthetic dataset
    col_idx = {c: i for i, c in enumerate(cfg.feature_cols)}
    assert np.isfinite(X[0, col_idx["pe_ttm"]])
    assert np.isfinite(X[0, col_idx["industry_code"]])
    assert np.isfinite(X[0, col_idx["margin_balance_ratio"]])


def test_iter_ssot_cross_section_ranker_groups_v3_maps_blank_industry_to_unknown(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=70, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.1 + i * 0.01,
                        "low": 9.9 + i * 0.01,
                        "close": 10.0 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 0.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(
        basic_dir / "stock_basic_20250101.csv",
        pd.DataFrame(
            [
                {"ts_code": "000001.SZ", "industry": ""},
                {"ts_code": "000002.SZ", "industry": None},
            ]
        ),
    )

    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v3",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "ps_ttm",
            "dv_ttm",
            "turnover_rate_f",
            "total_mv_log",
            "circ_mv_log",
            "industry_code",
            "margin_balance_ratio",
            "margin_buy_chg_5d",
        ),
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    it, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
    )

    g = next(iter(it))
    X = _require_ndarray(g["X"])
    col_idx = {c: i for i, c in enumerate(cfg.feature_cols)}
    assert np.isfinite(X[0, col_idx["industry_code"]])
    assert np.isfinite(X[1, col_idx["industry_code"]])
    industry_code_map = _require_mapping(stats.get("industry_code_map"))
    assert "unknown" in industry_code_map


def test_iter_ssot_cross_section_ranker_groups_v3_rejects_future_stock_basic_snapshot_by_default(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=70, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.1 + i * 0.01,
                        "low": 9.9 + i * 0.01,
                        "close": 10.0 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 0.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(
        basic_dir / "stock_basic_20250312.csv",
        pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols]),
    )

    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v3",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "ps_ttm",
            "dv_ttm",
            "turnover_rate_f",
            "total_mv_log",
            "circ_mv_log",
            "industry_code",
            "margin_balance_ratio",
            "margin_buy_chg_5d",
        ),
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd="20250311",
        embargo_trading_days=0,
    )

    it, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
    )

    g = next(iter(it))
    X = _require_ndarray(g["X"])
    col_idx = {c: i for i, c in enumerate(cfg.feature_cols)}
    assert np.isfinite(X[0, col_idx["industry_code"]])
    stock_basic_snapshot = _require_mapping(stats.get("stock_basic_snapshot"))
    assert bool(stock_basic_snapshot.get("fallback_used")) is False
    assert str(stock_basic_snapshot.get("status") or "") == "missing"
