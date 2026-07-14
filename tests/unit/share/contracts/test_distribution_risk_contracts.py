"""
文件路径：tests/unit/share/contracts/test_distribution_risk_contracts.py
文件名：test_distribution_risk_contracts.py
文件职责：
- 验证出货风险 research-only 共享契约字段与序列化口径稳定；
- 防止后续 T/S/R/D 四轨各自漂移出第二套字段名。
"""

from __future__ import annotations

from typing import Any, cast

from share.contracts.distribution_risk_contracts import (
    DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS,
    DistributionPlanAdjustment,
    DistributionRiskFact,
    DistributionRiskFactDict,
    DistributionRiskSourceDatesDict,
)
from share.contracts.model_version_contracts import (
    DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION,
    DISTRIBUTION_RISK_FACT_SCHEMA_VERSION,
)


def test_distribution_risk_schema_versions_are_stable() -> None:
    assert DISTRIBUTION_RISK_FACT_SCHEMA_VERSION == "distribution_risk_fact_v1"
    assert DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION == "distribution_plan_adjustment_v1"


def test_distribution_risk_observation_feature_columns_are_contract_owned() -> None:
    assert DISTRIBUTION_RISK_OBSERVATION_FEATURE_COLUMNS == (
        "distribution_risk_score",
        "confidence_score",
        "rolling_3d_distribution_risk_score_mean",
        "rolling_3d_distribution_risk_score_max",
        "rolling_3d_confidence_score_mean",
        "rolling_3d_high_or_critical_days",
    )


def test_distribution_risk_fact_round_trip_preserves_core_fields() -> None:
    fact = DistributionRiskFact(
        as_of_date="2026-05-30",
        ts_code="688347.SH",
        risk_score=82.5,
        risk_level="high",
        confidence_score=0.78,
        confidence_level="high",
        structure_distribution_risk_score=76.0,
        dragon_tiger_sell_pressure_score=88.0,
        market_confirmation_score=63.0,
        hit_reasons=["dragon_tiger_strong_net_sell", "high_position_context"],
        source_dates={
            "structure_trade_date": "2026-05-29",
            "dragon_tiger_trade_date": "2026-05-29",
            "market_trade_date": "2026-05-30",
            "fact_generated_at": "2026-05-30T09:00:00+08:00",
        },
        data_freshness=0,
        usage_boundary="research_only",
        metadata={"track_id": "t_track"},
    )

    payload = fact.to_dict()
    restored = DistributionRiskFact.from_dict(cast(dict[str, Any], payload))

    assert payload["schema_version"] == DISTRIBUTION_RISK_FACT_SCHEMA_VERSION
    assert restored.schema_version == DISTRIBUTION_RISK_FACT_SCHEMA_VERSION
    assert restored.ts_code == "688347.SH"
    assert restored.risk_score == 82.5
    assert restored.source_dates["fact_generated_at"] == "2026-05-30T09:00:00+08:00"
    assert restored.validate_minimal() == []


def test_distribution_risk_fact_dict_covers_current_producer_fields() -> None:
    fact_fields = set(DistributionRiskFactDict.__annotations__)
    source_date_fields = set(DistributionRiskSourceDatesDict.__annotations__)

    assert "producer_version" in fact_fields
    assert "symbol" in fact_fields
    assert "market_intraday_confirmation_score" in fact_fields
    assert "research_only" in fact_fields
    assert "formal_use_allowed" in fact_fields
    assert "diagnostics" in fact_fields
    assert "market_intraday_confirmation_trade_date" in source_date_fields


def test_distribution_risk_fact_validate_minimal_marks_missing_fact_generated_at() -> None:
    fact = DistributionRiskFact(
        as_of_date="2026-05-30",
        ts_code="688347.SH",
        source_dates={},
    )

    assert "source_dates_missing:fact_generated_at" in fact.validate_minimal()


def test_distribution_plan_adjustment_round_trip_preserves_paths_and_status() -> None:
    adjustment = DistributionPlanAdjustment(
        as_of_date="2026-05-30",
        baseline_plan_path="reports/trader_plans/2026-05-30/trading_plan_baseline.json",
        final_plan_path="reports/trader_plans/2026-05-30/trading_plan_final.json",
        adopted_formal_plan_path="reports/trader_plans/2026-05-30/trading_plan_final.json",
        adjustment_status="final_generated_research_only",
        generated_at="2026-05-30T09:00:00+08:00",
        dragon_tiger_data_ready=True,
        adjusted_symbols=["688347.SH"],
        blocked_symbols=["002407.SZ"],
        diff_summary={"buy_to_hold": ["688347.SH"]},
        reason_summary=["dragon_tiger_data_ready", "risk_level_high"],
        risk_snapshot={"688347.SH": {"risk_level": "high"}},
        usage_boundary="research_only",
        metadata={"track_id": "t_track"},
    )

    payload = adjustment.to_dict()
    restored = DistributionPlanAdjustment.from_dict(cast(dict[str, Any], payload))

    assert payload["schema_version"] == DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION
    assert restored.schema_version == DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION
    assert restored.adjustment_status == "final_generated_research_only"
    assert restored.final_plan_path.endswith("trading_plan_final.json")
    assert restored.validate_minimal() == []


def test_distribution_plan_adjustment_validate_minimal_marks_missing_required_paths() -> None:
    adjustment = DistributionPlanAdjustment(
        as_of_date="2026-05-30",
        baseline_plan_path="",
        adopted_formal_plan_path="",
        adjustment_status="baseline_only",
        generated_at="",
        dragon_tiger_data_ready=False,
    )

    issues = adjustment.validate_minimal()
    assert "missing_baseline_plan_path" in issues
    assert "missing_adopted_formal_plan_path" in issues
    assert "missing_generated_at" in issues
