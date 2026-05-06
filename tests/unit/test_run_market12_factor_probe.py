from __future__ import annotations

import numpy as np
import pandas as pd

from tools.run_market12_factor_probe import build_market12_factor_probe_report


def test_build_market12_factor_probe_report_ranks_strong_signal_higher() -> None:
    periods = 80
    dates = pd.date_range("2025-01-01", periods=periods, freq="D")
    driver = np.linspace(-1.0, 1.0, periods, dtype=float)
    daily_ret = 0.002 + 0.008 * driver
    close = 100.0 * np.cumprod(1.0 + daily_ret)

    facts_frame = pd.DataFrame(
        {
            "trade_date": dates,
            "volatility_percentile": driver,
            "volume_ratio": np.zeros(periods, dtype=float),
            "market_env_probability_top1": np.linspace(0.3, 0.8, periods, dtype=float),
            "market_env_probability_top2_margin": np.linspace(0.05, 0.4, periods, dtype=float),
            "market_env_prob_high_volatility": np.where(driver > 0.2, 0.7, 0.1),
        }
    )
    index_frame = pd.DataFrame(
        {
            "trade_date": dates,
            "close": close,
        }
    )

    report = build_market12_factor_probe_report(
        facts_frame=facts_frame,
        index_frame=index_frame,
        candidate_features=["volatility_percentile", "volume_ratio", "missing_col"],
        feature_profile="index_core_v2",
        index_symbol="000300.SH",
        probe_scope="unit_test",
        horizons=(5, 10),
        quantile_bucket_count=5,
    )

    rankings = list(report["feature_rankings"])
    assert rankings[0]["feature_name"] == "volatility_percentile"
    assert float(rankings[0]["score"]) > float(rankings[1]["score"])
    missing_row = next(row for row in rankings if row["feature_name"] == "missing_col")
    assert missing_row["status"] == "missing_column"
    assert "volatility_percentile" in list(report["recommended_probe_features"])
