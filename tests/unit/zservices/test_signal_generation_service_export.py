"""
文件路径：tests/unit/zservices/test_signal_generation_service_export.py
文件名：test_signal_generation_service_export.py
主要职责：回归保护：SIGNAL_GENERATION 的 canonical 数据口径来自已落盘 TradingPlan（signals 字段），而不是 UI/候选池自造语义。
"""

from __future__ import annotations

from zservices.trading.signal_generation_service import (
    export_signals_dataframe_from_trading_plan,
)


def test_export_signals_dataframe_from_trading_plan_has_stable_contract() -> None:
    plan = {
        "plan_metadata": {"as_of_date": "2026-01-07", "trader_type": "default"},
        "trading_plan": {"orders": [], "status": "ok"},
        "signals": [
            {
                "symbol": "000001.SZ",
                "target_position": 0.2,
                "signal_strength": 0.7,
                "confidence": 0.9,
                "strength_explanation_owner": "effective_scores_rank_based_strength_supplier",
                "strength_explanation_owner_status": "replacement_strength_supplier_fields_retained",
                "strength_explanation_source": "rank_based_effective_score_v1",
                "effective_scores_strength_consumer_source": "effective_scores_rank_based_strength_fields_only",
                "effective_scores_strength_consumer_status": "rank_based_strength_fields_applied",
                "source_traders": ["stable", "trend"],
                "owner_trader": "stable",
                "seat_id": "stable",
                "supporting_traders": ["trend"],
            }
        ],
    }
    df = export_signals_dataframe_from_trading_plan(full_plan=plan, analysis_date="2026-01-07")

    assert df is not None
    assert df.shape[0] == 1
    assert set(df.columns) >= {
        "symbol",
        "position_size",
        "signal_strength",
        "confidence",
        "strength_explanation_owner",
        "strength_explanation_owner_status",
        "strength_explanation_source",
        "effective_scores_strength_consumer_source",
        "effective_scores_strength_consumer_status",
        "analysis_date",
        "owner_trader",
        "seat_id",
        "supporting_traders",
    }
    row = df.iloc[0].to_dict()
    assert row["symbol"] == "000001.SZ"
    assert float(row["position_size"]) == 0.2
    assert row["owner_trader"] == "stable"
    assert row["seat_id"] == "stable"
    assert row["supporting_traders"] == ["trend"]
    assert row["source_traders"] == ["stable", "trend"]
    assert row["strength_explanation_owner"] == "effective_scores_rank_based_strength_supplier"
    assert row["strength_explanation_owner_status"] == "replacement_strength_supplier_fields_retained"
    assert row["strength_explanation_source"] == "rank_based_effective_score_v1"
    assert row["effective_scores_strength_consumer_source"] == "effective_scores_rank_based_strength_fields_only"
    assert row["effective_scores_strength_consumer_status"] == "rank_based_strength_fields_applied"


def test_export_signals_dataframe_from_trading_plan_keeps_empty_seat_columns() -> None:
    plan = {"signals": [{"symbol": "000002.SZ", "target_position": 0.15, "signal_strength": 0.8, "confidence": 0.6}]}
    df = export_signals_dataframe_from_trading_plan(full_plan=plan, analysis_date="2026-01-08")

    assert set(df.columns) >= {
        "owner_trader",
        "seat_id",
        "supporting_traders",
        "strength_explanation_owner",
        "effective_scores_strength_consumer_source",
    }
    row = df.iloc[0].to_dict()
    assert row["owner_trader"] is None
    assert row["seat_id"] is None
