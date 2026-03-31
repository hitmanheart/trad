"""
文件路径：tests/unit/strategies/test_moe_feature_builder_fundamental_contract.py
文件名：test_moe_feature_builder_fundamental_contract.py
文件职责：验证历史 MoE FeatureBuilder 在退役 FundamentalAnalyzer 后，改为使用本地 daily_basic 共享服务承接基本面特征。
"""

from pathlib import Path

import pandas as pd

from strategies.moe.feature_builder import FeatureBuilder


def _write_daily_basic_snapshot(
    base: Path,
    *,
    as_of_yyyymmdd: str,
    rows: list[dict[str, object]],
) -> Path:
    daily_dir = base / "trad_data" / "unified" / "raw" / "stock" / "fundamental" / "daily"
    daily_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(daily_dir / f"{as_of_yyyymmdd}_fundamental.csv", index=False)
    return daily_dir


def test_feature_builder_uses_local_daily_basic_service_only(tmp_path: Path) -> None:
    daily_dir = _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20260327",
        rows=[
            {
                "ts_code": "000001.SZ",
                "trade_date": "20260327",
                "pe": 11.5,
                "pb": 1.2,
                "ps": 2.4,
                "dv_ttm": 1.8,
            }
        ],
    )

    builder = FeatureBuilder(
        {
            "enable_technical": False,
            "enable_fundamental": True,
            "enable_market_env": False,
            "fundamental_config": {"root_dir": str(daily_dir)},
        }
    )
    market_data = pd.DataFrame(
        {
            "timestamp": pd.to_datetime(["2026-03-26", "2026-03-27"]),
            "close": [10.0, 10.5],
        }
    )

    feature_set = builder.build_features(
        market_data=market_data,
        stock_code="000001.SZ",
        use_cache=False,
    )

    assert builder.fundamental_analyzer is None
    assert builder.fundamental_service is not None
    assert feature_set.features["pe_ratio"] == 11.5
    assert feature_set.features["pb_ratio"] == 1.2
    assert "roe" not in feature_set.features
    assert "debt_ratio" not in feature_set.features
    assert "revenue_growth" not in feature_set.features
    assert "profit_margin" not in feature_set.features


def test_feature_builder_daily_basic_lookup_accepts_plain_stock_code(tmp_path: Path) -> None:
    daily_dir = _write_daily_basic_snapshot(
        tmp_path,
        as_of_yyyymmdd="20260327",
        rows=[
            {
                "ts_code": "600000.SH",
                "trade_date": "20260327",
                "pe": 8.8,
                "pb": 0.9,
                "ps": 1.1,
                "dv_ttm": 2.2,
            }
        ],
    )

    builder = FeatureBuilder(
        {
            "enable_technical": False,
            "enable_fundamental": True,
            "enable_market_env": False,
            "fundamental_config": {"root_dir": str(daily_dir)},
        }
    )
    market_data = pd.DataFrame(
        {
            "trade_date": ["20260327"],
            "close": [9.5],
        }
    )

    feature_set = builder.build_features(
        market_data=market_data,
        stock_code="600000",
        use_cache=False,
    )

    assert feature_set.features["pe_ratio"] == 8.8
    assert feature_set.features["pb_ratio"] == 0.9
