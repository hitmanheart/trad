"""路径：tests/trad_data/test_stock_pool_manager_local_features.py
文件：test_stock_pool_manager_local_features.py
职责：回归测试：Universe 过滤应优先复用本地快照派生字段，且缺字段/缺能力时可自适应跳过并可观测。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

import pandas as pd

if TYPE_CHECKING:
    from trad_data.stock_pool_manager import StockPoolManager


def _make_spm(stock_pool_config: dict) -> StockPoolManager:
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
            "trend_persistence_10d": [0.7, 0.6, None],
            "pullback_from_20d_high": [-0.05, -0.08, None],
            "structure_pullback_quality": [0.61, 0.45, None],
            "structure_distribution_risk_score": [0.12, 0.28, None],
            # 000003 < 12，应被剔除；None 视为未知保留
            "float_mv_billion": [20.0, 5.0, None],
        }
    )

    captured: dict[str, object] = {}

    def _fake_compute_local_market_features(*, symbols: list[str], **kwargs):  # noqa: ANN001
        captured.update(kwargs)
        return feats[feats["symbol"].astype(str).isin([str(s) for s in symbols])].copy()

    with patch.object(spm, "_compute_local_market_features", side_effect=_fake_compute_local_market_features):
        filtered, report = spm.filter_junk_stocks_with_report(stocks, as_of_date="2026-01-22")

    assert isinstance(filtered, pd.DataFrame)
    assert not filtered.empty
    assert set(filtered["symbol"].astype(str).tolist()) == {"000001.SZ", "000005.SZ"}
    for col in (
        "avg_amount_60d",
        "close_latest",
        "float_mv_billion",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    ):
        assert col in filtered.columns

    assert isinstance(report, list)
    assert any(isinstance(x, dict) and x.get("step") == "local_market_features" for x in report)
    assert captured["as_of_yyyymmdd"] == "20260122"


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

    with patch.object(spm, "_compute_local_market_features", return_value=pd.DataFrame()):
        filtered, report = spm.filter_junk_stocks_with_report(stocks)

    assert isinstance(filtered, pd.DataFrame)
    assert set(filtered["symbol"].astype(str).tolist()) == {"000001.SZ"}

    assert isinstance(report, list)
    lm = [x for x in report if isinstance(x, dict) and x.get("step") == "local_market_features"]
    assert lm, "report should include local_market_features step"
    assert any((not bool(x.get("executed"))) or x.get("skip_reason") or x.get("error") for x in lm)


def test_historical_stock_pool_rejects_missing_point_in_time_stock_basic() -> None:
    spm = _make_spm({"st_threshold": True})

    with patch(
        "share.utils.stock_basic_snapshot.load_latest_stock_basic_snapshot",
        return_value=(pd.DataFrame(), {"status": "missing", "as_of_yyyymmdd": "20260122"}),
    ):
        pool = spm.build_stock_pool(as_of_date="2026-01-22")

    assert pool.empty


def test_compute_local_market_features_adds_trend_pullback_and_structure_fields(tmp_path: Path) -> None:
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

    daily_dir = tmp_path / "stock_daily"
    share_dir = tmp_path / "share_capital"
    fullscope_dir = tmp_path / "structure_intent_fullscope"
    daily_dir.mkdir(parents=True, exist_ok=True)
    share_dir.mkdir(parents=True, exist_ok=True)
    fullscope_dir.mkdir(parents=True, exist_ok=True)

    closes = [10 + i for i in range(21)] + [28]
    for idx, close in enumerate(closes, start=1):
        ymd = f"202601{idx:02d}"
        pd.DataFrame(
            {
                "symbol": ["000001.SZ"],
                "close": [float(close)],
                "amount": [1000.0 + idx],
            }
        ).to_csv(daily_dir / f"{ymd}_stock_daily.csv", index=False)

    pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "float_market_value": [200000.0],
        }
    ).to_csv(share_dir / "20260122_share_capital.csv", index=False)

    report_payload = {
        "results": {
            "windows": [
                {
                    "status": "ready",
                    "trade_date": "2026-01-22",
                    "symbol_readout_map": {
                        "000001.SZ": {
                            "structure_scores": {
                                "pullback_quality": 0.74,
                                "distribution_risk_score": 0.18,
                            }
                        }
                    },
                }
            ]
        }
    }
    (fullscope_dir / "structure_intent_report_last.json").write_text(
        json.dumps(report_payload, ensure_ascii=False),
        encoding="utf-8",
    )

    with (
        patch.object(spm, "_get_unified_stock_daily_dir", return_value=daily_dir),
        patch.object(spm, "_get_unified_share_capital_daily_dir", return_value=share_dir),
        patch.object(spm, "_get_structure_intent_fullscope_dir", return_value=fullscope_dir),
        patch(
            "zservices.data.stock_behavior_runtime.load_stock_behavior_daily_frame",
            return_value=(pd.DataFrame(), {}),
        ),
    ):
        feats = spm._compute_local_market_features(
            symbols=["000001.SZ"],
            as_of_yyyymmdd="20260122",
        )

    assert isinstance(feats, pd.DataFrame)
    assert len(feats) == 1
    row = feats.iloc[0]
    assert row["symbol"] == "000001.SZ"
    assert row["trend_persistence_10d"] == 0.9
    assert abs(float(row["pullback_from_20d_high"]) - (28.0 / 30.0 - 1.0)) < 1e-9
    assert row["structure_pullback_quality"] == 0.74
    assert row["structure_distribution_risk_score"] == 0.18


def test_structure_intent_resolver_prefers_dated_history_over_mutable_latest(
    tmp_path: Path,
) -> None:
    from trad_data.stock_pool_manager import resolve_structure_intent_window

    root = tmp_path / "structure_intent_fullscope"
    history = root / "structure_intent_report_history"
    history.mkdir(parents=True, exist_ok=True)
    dated = history / "2026-01-22_probe.json"
    dated.write_text(
        json.dumps(
            {
                "results": {
                    "windows": [
                        {
                            "status": "ready",
                            "trade_date": "2026-01-22",
                            "symbol_readout_map": {"000001.SZ": {"source": "history"}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )
    (root / "structure_intent_report_last.json").write_text(
        json.dumps(
            {
                "results": {
                    "windows": [
                        {
                            "status": "ready",
                            "trade_date": "2026-01-22",
                            "symbol_readout_map": {"000001.SZ": {"source": "latest"}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    path, window = resolve_structure_intent_window(
        root=root,
        trade_date="2026-01-22",
    )

    assert path == dated
    assert isinstance(window, dict)
    assert window["symbol_readout_map"]["000001.SZ"]["source"] == "history"


def test_structure_intent_resolver_strict_mode_requires_exact_dated_history(
    tmp_path: Path,
) -> None:
    from trad_data.stock_pool_manager import resolve_structure_intent_window

    root = tmp_path / "structure_intent_fullscope"
    root.mkdir(parents=True, exist_ok=True)
    (root / "structure_intent_report_last.json").write_text(
        json.dumps(
            {
                "results": {
                    "windows": [
                        {
                            "status": "ready",
                            "trade_date": "2026-01-22",
                            "symbol_readout_map": {"000001.SZ": {}},
                        }
                    ]
                }
            }
        ),
        encoding="utf-8",
    )

    path, window = resolve_structure_intent_window(
        root=root,
        trade_date="2026-01-22",
        require_dated_history=True,
    )

    assert path is None
    assert window is None


def test_compute_local_market_features_merges_ready_stock_behavior_fields(tmp_path: Path) -> None:
    stock_pool_cfg = {"st_threshold": True}
    spm = _make_spm(stock_pool_cfg)

    daily_dir = tmp_path / "stock_daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(1, 23):
        ymd = f"202601{idx:02d}"
        pd.DataFrame(
            {"symbol": ["000001.SZ"], "close": [10.0 + idx], "amount": [1000.0 + idx]}
        ).to_csv(daily_dir / f"{ymd}_stock_daily.csv", index=False)

    behavior = pd.DataFrame(
        {
            "symbol": ["000001.SZ"],
            "relative_strength_20d": [0.12],
            "amount_ratio_10v10": [1.3],
            "energy_confirm_uptrend": [0.7],
        }
    )
    with (
        patch.object(spm, "_get_unified_stock_daily_dir", return_value=daily_dir),
        patch.object(spm, "_get_unified_share_capital_daily_dir", return_value=tmp_path / "share_capital"),
        patch.object(spm, "_get_structure_intent_fullscope_dir", return_value=tmp_path / "structure_intent_fullscope"),
        patch(
            "zservices.data.stock_behavior_runtime.load_stock_behavior_daily_frame",
            return_value=(behavior, {"ready_ratio": 1.0}),
        ),
    ):
        feats = spm._compute_local_market_features(
            symbols=["000001.SZ"],
            as_of_yyyymmdd="20260122",
        )

    row = feats.iloc[0]
    assert row["relative_strength_20d"] == 0.12
    assert row["amount_ratio_10v10"] == 1.3
    assert row["energy_confirm_uptrend"] == 0.7
