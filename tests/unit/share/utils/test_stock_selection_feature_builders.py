"""
文件路径：tests/unit/share/utils/test_stock_selection_feature_builders.py
文件名：test_stock_selection_feature_builders.py
文件职责：
- 契约/回归测试：验证中性命名实现入口 `stock_selection_feature_builders` 的多版本输出字段齐全、数值有限；
- 锁定 v2-v8 builder 的兼容行为，避免后续重构误改正式/历史口径。
"""

from __future__ import annotations

import pandas as pd

from share.contracts.sector_moneyflow_feature_contracts import (
    SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES,
    SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES,
)
from share.utils.stock_selection_feature_builders import (
    LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES,
    MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES,
    SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES,
    STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES,
    build_stock_selection_features_v2,
    build_stock_selection_features_v3,
    build_stock_selection_features_v5,
    build_stock_selection_features_v6,
    build_stock_selection_features_v7_sector_resonance_candidate,
    build_stock_selection_features_v8_large_order_flow_candidate,
    build_stock_selection_features_v9_structure_intent_candidate,
    build_stock_selection_features_v10_1_market_heat_plus_structure_candidate,
)


def _mk_df() -> pd.DataFrame:
    idx = pd.date_range("2025-01-01", periods=80, freq="D")
    df = pd.DataFrame(
        {
            "open": [10.0 + i * 0.01 for i in range(len(idx))],
            "high": [10.1 + i * 0.01 for i in range(len(idx))],
            "low": [9.9 + i * 0.01 for i in range(len(idx))],
            "close": [10.0 + i * 0.01 for i in range(len(idx))],
            "volume": [1000.0 + (i % 5) * 10.0 for i in range(len(idx))],
        },
        index=idx,
    )
    return df


def _mk_business_day_df() -> pd.DataFrame:
    idx = pd.bdate_range("2024-12-02", periods=90)
    df = pd.DataFrame(
        {
            "open": [10.0 + i * 0.1 for i in range(len(idx))],
            "high": [10.2 + i * 0.1 for i in range(len(idx))],
            "low": [9.8 + i * 0.1 for i in range(len(idx))],
            "close": [10.0 + i * 0.1 for i in range(len(idx))],
            "volume": [1000.0 + i * 5.0 for i in range(len(idx))],
        },
        index=idx,
    )
    return df


def test_build_stock_selection_features_v2_returns_none_on_missing_required_fields() -> None:
    df = _mk_df().drop(columns=["volume"])
    out = build_stock_selection_features_v2(ohlcv_df=df, as_of_date="2025-02-15")
    assert out is None


def test_build_stock_selection_features_v2_happy_path_has_expected_keys() -> None:
    df = _mk_df()
    # Ensure enough history for default ret_windows (includes 60d).
    out = build_stock_selection_features_v2(ohlcv_df=df, as_of_date="2025-03-20")
    assert isinstance(out, dict)

    # v1 compatibility keys
    for k in ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]:
        assert k in out

    # v2 extra return windows default includes 5/10/20/60
    for k in ["return_5d", "return_10d", "return_60d"]:
        assert k in out

    # ATR is optional; if present, must be finite
    if "atr_20d" in out:
        assert float(out["atr_20d"]) == out["atr_20d"]


def test_build_stock_selection_features_v2_non_trade_day_uses_last_available_history_only() -> None:
    df = _mk_business_day_df()

    friday = build_stock_selection_features_v2(ohlcv_df=df, as_of_date="2025-03-21")
    weekend = build_stock_selection_features_v2(ohlcv_df=df, as_of_date="2025-03-22")
    monday = build_stock_selection_features_v2(ohlcv_df=df, as_of_date="2025-03-24")

    assert isinstance(friday, dict)
    assert isinstance(weekend, dict)
    assert isinstance(monday, dict)
    assert weekend["avg_amount_60d"] == friday["avg_amount_60d"]
    assert weekend["return_5d"] == friday["return_5d"]
    assert weekend["return_20d"] == friday["return_20d"]
    assert weekend["avg_amount_60d"] != monday["avg_amount_60d"]
    assert weekend["return_5d"] != monday["return_5d"]


def test_build_stock_selection_features_v3_has_expected_keys_and_allows_missing_optional_sources() -> None:
    df = _mk_df()
    out = build_stock_selection_features_v3(ohlcv_df=df, as_of_date="2025-03-20", fundamental_row=None, industry_code=None)
    assert isinstance(out, dict)
    # v2 keys still present
    for k in ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d"]:
        assert k in out
    # v3 extra keys always present (may be NaN)
    for k in [
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        "industry_code",
        "sector_pct_change",
        "sector_turnover_rate",
        "sector_count",
        "margin_balance_ratio",
        "margin_buy_chg_5d",
    ]:
        assert k in out


def test_build_stock_selection_features_v3_allows_sector_code_fallback_to_industry_code() -> None:
    df = _mk_df()
    out = build_stock_selection_features_v3(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        fundamental_row=None,
        industry_code=None,
        sector_code=9,
        sector_pct_change=1.2,
        sector_turnover_rate=0.8,
        sector_count=123,
    )
    assert isinstance(out, dict)
    assert out["industry_code"] == 9.0
    assert out["sector_pct_change"] == 1.2
    assert out["sector_turnover_rate"] == 0.8
    assert out["sector_count"] == 123.0


def test_build_stock_selection_features_v3_computes_fundamental_industry_and_margin_features() -> None:
    df = _mk_df()
    out = build_stock_selection_features_v3(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        fundamental_row={
            "pe_ttm": 10.0,
            "pb": 1.2,
            "ps_ttm": 2.3,
            "dv_ttm": 0.5,
            "total_mv": 1000.0,
            "circ_mv": 100.0,
            "turnover_rate_f": 3.0,
        },
        industry_code=7,
        margin_balance=10.0,
        circ_mv=100.0,
        # 5d-ago=20 -> today=30 => 50%
        margin_buy_hist=[20.0, 21.0, 22.0, 23.0, 24.0, 30.0],
    )
    assert isinstance(out, dict)
    assert out["pe_ttm"] == 10.0
    assert out["pb"] == 1.2
    assert out["industry_code"] == 7.0
    assert out["margin_balance_ratio"] == 0.1
    assert abs(out["margin_buy_chg_5d"] - 0.5) < 1e-9


def test_build_stock_selection_features_v5_emits_market_behavior_and_risk_features() -> None:
    df = _mk_df()
    out = build_stock_selection_features_v5(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        fundamental_row={
            "pe_ttm": 10.0,
            "pb": 1.2,
            "ps_ttm": 2.3,
            "dv_ttm": 0.5,
            "total_mv": 1000.0,
            "circ_mv": 100.0,
            "turnover_rate_f": 3.0,
        },
        industry_code=7,
        margin_balance=10.0,
        circ_mv=100.0,
        margin_buy_hist=[20.0, 21.0, 22.0, 23.0, 24.0, 30.0],
        market_env_row={
            "market_env_probability_distribution_json": (
                '{"high_volatility":0.05,"low_volatility":0.15,'
                '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
            ),
            "market_env_confidence": 0.8,
            "market_trend_direction": "upward",
            "market_trend_strength": 0.6,
            "market_volatility_state": "low",
        },
        stock_behavior_row={
            "amplitude_mean_20d": 0.03,
            "gap_up_freq_20d": 0.2,
            "limit_up_like_freq_60d": 0.05,
            "long_upper_shadow_freq_20d": 0.1,
            "long_lower_shadow_freq_20d": 0.15,
            "turnover_spike_freq_20d": 0.25,
            "return_skew_20d": 0.3,
            "crash_tail_ratio_20d": 0.05,
        },
    )
    assert isinstance(out, dict)
    for k in [
        "ma_spread_5_20",
        "trend_persistence_10d",
        "pullback_from_20d_high",
        "upside_capture_5d",
        "mfe_5d",
        "profit_loss_asymmetry_5d",
        "market_env_prob_trend_up",
        "market_env_probability_top2_margin",
        "amplitude_mean_20d",
        "crash_tail_ratio_20d",
    ]:
        assert k in out


def test_build_stock_selection_features_v6_excludes_history_only_sector_moneyflow_fields() -> None:
    df = _mk_df()
    out = build_stock_selection_features_v6(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        industry_net_amount=12.0,
        industry_flow_balance_ratio=0.4,
        industry_net_amount_per_company=0.2,
        concept_net_amount=8.0,
        concept_flow_balance_ratio=0.3,
        sector_heat_level_code=1.0,
        sector_heat_strength=0.7,
        sector_heat_persistence=0.6,
        sector_breadth_ratio=0.55,
        sector_concentration_hhi=0.2,
    )
    assert isinstance(out, dict)
    for name in SECTOR_MONEYFLOW_TOP3_FORMAL_FEATURE_NAMES:
        assert name in out
    for name in SECTOR_MONEYFLOW_HISTORY_ONLY_FEATURE_NAMES:
        assert name not in out


def test_build_stock_selection_features_v7_sector_resonance_candidate_adds_shadow_fields() -> None:
    df = _mk_df()
    resonance_row = {
        "sector_heat_resonance_score": 0.55,
        "sector_heat_resonance_level_code": 1.0,
        "sector_heat_trend_phase_code": 2.0,
        "sector_heat_3d_signal": 1.0,
        "sector_heat_10d_signal": 1.0,
        "sector_heat_20d_signal": 0.0,
    }

    out = build_stock_selection_features_v7_sector_resonance_candidate(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        sector_heat_strength=0.7,
        sector_heat_persistence=0.6,
        sector_breadth_ratio=0.55,
        sector_concentration_hhi=0.2,
        sector_resonance_row=resonance_row,
    )

    assert isinstance(out, dict)
    assert out["sector_heat_resonance_score"] == 0.55
    assert "sector_heat_level_code" not in out
    assert "sector_heat_resonance_level_code" not in SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES
    assert "sector_heat_trend_phase_code" not in SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES
    assert "sector_heat_resonance_level_code" not in out
    assert "sector_heat_trend_phase_code" not in out
    for name in SECTOR_RESONANCE_CANDIDATE_FEATURE_NAMES:
        assert name in out


def test_build_stock_selection_features_v8_large_order_flow_candidate_adds_s4_fields() -> None:
    df = _mk_df()

    out = build_stock_selection_features_v8_large_order_flow_candidate(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        fund_flow_row={
            "buy_sm_amount": 10.0,
            "sell_sm_amount": 10.0,
            "buy_md_amount": 20.0,
            "sell_md_amount": 20.0,
            "buy_lg_amount": 30.0,
            "sell_lg_amount": 10.0,
            "buy_elg_amount": 20.0,
            "sell_elg_amount": 5.0,
        },
    )

    assert isinstance(out, dict)
    assert out["large_order_buy_ratio"] == 50.0 / 125.0
    assert out["large_order_net_buy_ratio"] == 35.0 / 125.0
    assert out["large_order_net_buy_amount"] == 35.0
    for name in LARGE_ORDER_FLOW_CANDIDATE_FEATURE_NAMES:
        assert name in out


def test_build_stock_selection_features_v9_structure_intent_candidate_adds_research_scores() -> None:
    df = _mk_df()

    out = build_stock_selection_features_v9_structure_intent_candidate(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        structure_intent_row={
            "structure_scores": {
                "pullback_quality": 0.74,
                "distribution_risk_score": 0.18,
            }
        },
    )

    assert isinstance(out, dict)
    assert out["structure_pullback_quality"] == 0.74
    assert out["structure_distribution_risk_score"] == 0.18
    for name in STRUCTURE_INTENT_CANDIDATE_FEATURE_NAMES:
        assert name in out


def test_build_stock_selection_features_v10_1_market_heat_plus_structure_candidate_adds_heat_location_and_structure() -> None:
    df = _mk_df()

    out = build_stock_selection_features_v10_1_market_heat_plus_structure_candidate(
        ohlcv_df=df,
        as_of_date="2025-03-20",
        stock_behavior_row={
            "relative_strength_20d": 0.22,
            "volume_ratio_10d": 1.41,
        },
        structure_intent_row={
            "structure_scores": {
                "pullback_quality": 0.61,
                "distribution_risk_score": 0.12,
            }
        },
    )

    assert isinstance(out, dict)
    assert out["relative_strength_20d"] == 0.22
    assert out["volume_ratio_10d"] == 1.41
    assert out["structure_pullback_quality"] == 0.61
    assert out["structure_distribution_risk_score"] == 0.12
    for name in MARKET_HEAT_PLUS_STRUCTURE_CANDIDATE_FEATURE_NAMES:
        assert name in out
