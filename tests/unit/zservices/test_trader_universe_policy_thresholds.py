"""
文件路径：tests/unit/zservices/test_trader_universe_policy_thresholds.py
文件名：test_trader_universe_policy_thresholds.py
文件职责：验证 CandidateGeneration 的 trader_universe_policy 阈值过滤与"万元别名"不脑裂。
"""

from __future__ import annotations

import pandas as pd


def _df3() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "symbol": ["A", "B", "C"],
            "avg_amount_60d": [100.0, 500.0, 1000.0],
            "float_mv_billion": [1.0, 1.0, 1.0],
            "return_20d": [0.1, 0.2, 0.3],
            "volatility_20d": [0.05, 0.10, 0.15],
        }
    )


def test_threshold_min_avg_amount_60d_filters_rows() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    ranked, decision = rank_universe_for_trader(
        _df3(),
        trader_type="stable",
        policy_config={"min_avg_amount_60d": 600.0},
    )
    assert bool(decision.degraded) is False
    assert ranked["symbol"].tolist() == ["C"]


def test_threshold_min_avg_amount_60d_wan_alias_converts_to_yuan() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    ranked, _decision = rank_universe_for_trader(
        _df3(),
        trader_type="stable",
        # 0.06 万元 = 600 元
        policy_config={"min_avg_amount_60d_wan": 0.06},
    )
    assert ranked["symbol"].tolist() == ["C"]


def test_threshold_alias_does_not_override_explicit_yuan() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    ranked, _decision = rank_universe_for_trader(
        _df3(),
        trader_type="stable",
        policy_config={"min_avg_amount_60d": 200.0, "min_avg_amount_60d_wan": 0.06},
    )
    # explicit yuan threshold=200 keeps B and C (A filtered out)
    assert ranked["symbol"].tolist() == ["C", "B"]


def test_explorer_default_policy_reduces_recent_return_dominance() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["TRENDY", "EXPLR"],
            "avg_amount_60d": [1000.0, 1000.0],
            "float_mv_billion": [10.0, 10.0],
            "return_20d": [0.50, 0.05],
            "volatility_20d": [0.05, 0.30],
        }
    )

    trend_ranked, _ = rank_universe_for_trader(df, trader_type="trend")
    explorer_ranked, _ = rank_universe_for_trader(df, trader_type="explorer")

    assert trend_ranked["symbol"].tolist()[0] == "TRENDY"
    assert explorer_ranked["symbol"].tolist()[0] == "EXPLR"


def test_opportunistic_prefers_elastic_winner_while_explorer_can_surface_reversal() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["ELASTIC_WINNER", "VOLATILE_PULLBACK"],
            "avg_amount_60d": [1000.0, 1000.0],
            "float_mv_billion": [20.0, 20.0],
            "return_20d": [0.18, -0.12],
            "volatility_20d": [0.30, 0.30],
        }
    )

    opp_ranked, opp_decision = rank_universe_for_trader(df, trader_type="opportunistic")
    explorer_ranked, explorer_decision = rank_universe_for_trader(df, trader_type="explorer")

    assert opp_ranked["symbol"].tolist()[0] == "ELASTIC_WINNER"
    assert explorer_ranked["symbol"].tolist()[0] == "VOLATILE_PULLBACK"
    assert opp_decision.role_contract_version == "controlled_offensive_v2"
    assert explorer_decision.role_contract_version == "explorer_repair_v1"
    assert "return_20d(asymmetric_positive_preference_v2)" in opp_decision.divergence_seed_fields
    assert "return_20d(repair_zone_preference)" in explorer_decision.divergence_seed_fields


def test_custom_policy_weight_field_actually_changes_ranking() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["BASE", "BOOST"],
            "avg_amount_60d": [1000.0, 1000.0],
            "return_20d": [0.10, 0.10],
            "volatility_20d": [0.20, 0.20],
            "amount_ratio_10v10": [0.5, 5.0],
        }
    )

    ranked, decision = rank_universe_for_trader(
        df,
        trader_type="opportunistic",
        policy_config={"policy_weights": {"amount_ratio_10v10": 2.0}},
    )

    assert ranked["symbol"].tolist()[0] == "BOOST"
    assert "amount_ratio_10v10" in decision.used_fields


def test_used_fields_only_reports_actual_scored_columns_and_missing_columns_degrade() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["A", "B"],
            "avg_amount_60d": [1000.0, 1000.0],
            "return_20d": [0.10, 0.10],
            "volatility_20d": [0.20, 0.20],
            "energy_confirm_uptrend": [0.0, 1.0],
        }
    )

    ranked, decision = rank_universe_for_trader(
        df,
        trader_type="trend",
        policy_config={
            "policy_weights": {
                "energy_confirm_uptrend": 3.0,
                "relative_strength_20d": 2.0,
            }
        },
    )

    assert ranked["symbol"].tolist()[0] == "B"
    assert "energy_confirm_uptrend" in decision.used_fields
    assert "relative_strength_20d" not in decision.used_fields
    assert "missing_column_for_weight:relative_strength_20d" in decision.degrade_reason
    assert decision.degraded is True


def test_contextual_zero_weight_gate_zeroes_target_component_in_right_side_zone() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["RIGHT_SIDE"],
            "avg_amount_60d": [1000.0],
            "return_20d": [0.08],
            "volatility_20d": [0.03],
            "energy_confirm_uptrend": [0.20],
            "structure_pullback_quality": [0.95],
            "trend_persistence_10d": [0.80],
        }
    )

    ungated_ranked, _ = rank_universe_for_trader(
        df,
        trader_type="explorer",
        policy_config={
            "policy_weights": {
                "avg_amount_60d": 0.30,
                "return_20d": -0.05,
                "volatility_20d": 0.22,
                "energy_confirm_uptrend": 0.06,
                "trend_persistence_10d": 0.12,
                "structure_pullback_quality": 0.55,
            }
        },
    )
    ungated_score = float(ungated_ranked["_policy_score"].iloc[0])

    gated_ranked, decision = rank_universe_for_trader(
        df,
        trader_type="explorer",
        policy_config={
            "policy_weights": {
                "avg_amount_60d": 0.30,
                "return_20d": -0.05,
                "volatility_20d": 0.22,
                "energy_confirm_uptrend": 0.06,
                "trend_persistence_10d": 0.12,
                "structure_pullback_quality": 0.55,
            },
            "contextual_zero_weight_gates": [
                {
                    "target_weight_fields": [
                        "structure_pullback_quality",
                        "trend_persistence_10d",
                    ],
                    "conditions": [
                        {"field": "return_20d", "op": ">=", "value": 0.03},
                        {"field": "energy_confirm_uptrend", "op": ">=", "value": 0.10},
                    ],
                }
            ],
        },
    )

    gated_score = float(gated_ranked["_policy_score"].iloc[0])
    assert gated_score < ungated_score
    assert "structure_pullback_quality" in decision.used_fields
    assert "trend_persistence_10d" in decision.used_fields


def test_stable_minimal_challenger_gate_blocks_structure_push_for_weak_names() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["PROFIT_KEEPER", "POSTHOC_ONLY"],
            "float_mv_billion": [20.0, 20.0],
            "avg_amount_60d": [1000.0, 1000.0],
            "volatility_20d": [0.03, 0.03],
            "return_20d": [0.06, -0.04],
            "structure_pullback_quality": [0.70, 0.95],
            "structure_distribution_risk_score": [0.18, 0.10],
            "relative_strength_20d": [0.10, -0.05],
            "volume_ratio_10d": [1.10, 1.40],
        }
    )

    cfg = {
        "policy_weights": {
            "float_mv_billion": 0.8,
            "avg_amount_60d": 0.35,
            "volatility_20d": -1.1,
            "return_20d": 0.1,
            "structure_pullback_quality": 0.55,
            "structure_distribution_risk_score": -0.5,
            "relative_strength_20d": 0.18,
            "volume_ratio_10d": 0.12,
        },
        "contextual_zero_weight_gates": [
            {
                "target_weight_fields": [
                    "structure_pullback_quality",
                    "volume_ratio_10d",
                ],
                "conditions": [
                    {"field": "return_20d", "op": "<=", "value": 0.0},
                    {"field": "relative_strength_20d", "op": "<=", "value": 0.0},
                ],
            }
        ],
    }

    ranked, decision = rank_universe_for_trader(df, trader_type="stable", policy_config=cfg)

    assert ranked["symbol"].tolist()[0] == "PROFIT_KEEPER"
    assert "structure_pullback_quality" in decision.used_fields
    assert "structure_distribution_risk_score" in decision.used_fields
    assert "relative_strength_20d" in decision.used_fields
    assert "volume_ratio_10d" in decision.used_fields


def test_stable_minimal_challenger_reports_missing_relative_strength_if_unavailable() -> None:
    from zservices.trading.trader_universe_policy import rank_universe_for_trader

    df = pd.DataFrame(
        {
            "symbol": ["A", "B"],
            "float_mv_billion": [20.0, 20.0],
            "avg_amount_60d": [1000.0, 1000.0],
            "volatility_20d": [0.03, 0.03],
            "return_20d": [0.06, 0.05],
            "structure_pullback_quality": [0.70, 0.65],
            "structure_distribution_risk_score": [0.18, 0.20],
            "volume_ratio_10d": [1.10, 1.05],
        }
    )

    _ranked, decision = rank_universe_for_trader(
        df,
        trader_type="stable",
        policy_config={
            "policy_weights": {
                "structure_pullback_quality": 0.55,
                "structure_distribution_risk_score": -0.5,
                "relative_strength_20d": 0.18,
                "volume_ratio_10d": 0.12,
            }
        },
    )

    assert "structure_pullback_quality" in decision.used_fields
    assert "relative_strength_20d" not in decision.used_fields
    assert "missing_column_for_weight:relative_strength_20d" in decision.degrade_reason
