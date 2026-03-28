"""
文件路径：tests/unit/zservices/trading/test_stock_selection_moe_weekly_compare_service.py
文件名：test_stock_selection_moe_weekly_compare_service.py
文件职责：验证 LGBM 周对照推荐门禁不会再被“命中率更高但左尾更差”的假进步误导。
"""

from __future__ import annotations

import pytest

from share.contracts.evaluation_contracts import EvaluationResult
from share.contracts.evaluation_enums import EvaluationMode, EvaluatorType
from share.utils.stock_selection_moe_weekly_compare_service_helpers import (
    extract_engine_facts,
    extract_last_portfolio_value,
    summarize_order_rejections,
)
from zservices.trading.stock_selection_moe_weekly_compare_service import (
    ComparePolicy,
    _attach_equal_weight_excess_metrics,
    _build_lgbm_selector_override_from_manifest,
    _recommend,
    _resolve_deep_backtest_start_date,
    _summarize,
)


def _signal_summary(*, avg: float, hit: float, q10: float, q90: float, weeks: int = 12) -> dict[str, float | int]:
    return {
        "weeks": weeks,
        "avg_forward_return_mean": avg,
        "hit_rate_mean": hit,
        "forward_return_q10_mean": q10,
        "forward_return_q90_mean": q90,
    }


def test_compare_policy_defaults_all_traders_to_deep_backtest() -> None:
    policy = ComparePolicy()
    assert policy.deep_backtest_trader_types == ("stable", "trend", "opportunistic", "explorer")


def test_recommend_does_not_promote_when_signal_left_tail_is_much_worse() -> None:
    summary = {
        "trader": {
            "stable": {
                "signal_sl": _signal_summary(avg=0.010, hit=0.50, q10=-0.020, q90=0.050),
                "signal_lgbm": _signal_summary(avg=0.012, hit=0.52, q10=-0.055, q90=0.060),
            },
            "trend": {
                "signal_sl": _signal_summary(avg=0.011, hit=0.49, q10=-0.021, q90=0.055),
                "signal_lgbm": _signal_summary(avg=0.013, hit=0.53, q10=-0.058, q90=0.062),
            },
        }
    }

    rec = _recommend(summary, fairness_gate={"blocked": False})

    assert rec["decision"] == "keep_shadow"
    assert rec["reason"] == "mixed_results_across_traders"


def test_recommend_can_promote_when_avg_and_tail_and_upside_all_improve() -> None:
    summary = {
        "trader": {
            "stable": {
                "signal_sl": _signal_summary(avg=0.010, hit=0.50, q10=-0.025, q90=0.048),
                "signal_lgbm": _signal_summary(avg=0.013, hit=0.53, q10=-0.020, q90=0.057),
            },
            "trend": {
                "signal_sl": _signal_summary(avg=0.011, hit=0.49, q10=-0.024, q90=0.050),
                "signal_lgbm": _signal_summary(avg=0.014, hit=0.54, q10=-0.018, q90=0.061),
            },
        }
    }

    rec = _recommend(summary, fairness_gate={"blocked": False})

    assert rec["decision"] == "propose_promote"
    assert rec["reason"] == "lgbm_outperforms_sl_on_multi_trader_vote"


def test_extract_last_portfolio_value_supports_evaluation_result_portfolio_history() -> None:
    result = EvaluationResult(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        success=True,
        portfolio_history=[
            {"date": "2025-09-01", "portfolio_value": 100000.0},
            {"date": "2025-09-05", "portfolio_value": 99735.1509},
        ],
        metadata={"engine": "RealDailyBacktestEngine", "engine_facts": {"daily_returns": [0.01, -0.02]}},
    )

    assert extract_last_portfolio_value(result) == 99735.1509


def test_extract_engine_facts_supports_evaluation_result_metadata() -> None:
    result = EvaluationResult(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        success=True,
        metadata={
            "engine": "RealDailyBacktestEngine",
            "engine_facts": {"order_history": [{"status": "rejected", "reason": "cash"}]},
        },
    )

    facts = extract_engine_facts(result)

    assert facts["engine"] == "RealDailyBacktestEngine"
    assert isinstance(facts["order_history"], list)


def test_summarize_order_rejections_supports_evaluation_result_metadata_order_history() -> None:
    result = EvaluationResult(
        evaluator_type=EvaluatorType.BACKTEST,
        evaluation_mode=EvaluationMode.BACKTEST,
        success=True,
        metadata={
            "engine_facts": {
                "order_history": [
                    {"status": "rejected", "reason": "cash"},
                    {"status": "filled"},
                    {"status": "failed", "reason": "limit"},
                ]
            }
        },
    )

    summary = summarize_order_rejections(result)

    assert summary["rejected_count"] == 2
    assert summary["reject_reason_counts"] == {"cash": 1, "limit": 1}


def test_resolve_deep_backtest_start_date_adds_trading_day_warmup() -> None:
    trading_calendar = [
        "2025-09-25",
        "2025-09-26",
        "2025-09-29",
        "2025-09-30",
        "2025-10-08",
        "2025-10-09",
        "2025-10-10",
    ]

    assert (
        _resolve_deep_backtest_start_date(
            trading_calendar=trading_calendar,
            week_start="2025-10-08",
            min_bars=3,
        )
        == "2025-09-29"
    )


def test_summarize_carries_lgbm_selection_diagnostics_means() -> None:
    summary = _summarize(
        signal_weekly={
            "stable": {
                "sl": [],
                "lgbm": [
                    {
                        "avg_forward_return": 0.01,
                        "future_return_5d": 0.011,
                        "future_return_10d": 0.015,
                        "future_return_20d": 0.021,
                        "hit_rate": 0.5,
                        "forward_return_q10": -0.02,
                        "forward_return_q50": 0.01,
                        "forward_return_q90": 0.05,
                        "turnover": {"turnover": 0.2},
                        "selection_diagnostics": {
                            "top_candidate_diagnostics": [
                                {
                                    "score_up_prob": 0.8,
                                    "score_downside_risk": 0.2,
                                    "score_style_fit": 0.7,
                                },
                                {
                                    "score_up_prob": 0.6,
                                    "score_downside_risk": 0.3,
                                    "score_style_fit": 0.9,
                                },
                            ]
                        },
                    }
                ],
                "moe": [],
            }
        },
        deep_bt={},
        policy=ComparePolicy(),
    )

    stable_lgbm = ((summary.get("trader") or {}).get("stable") or {}).get("signal_lgbm") or {}
    assert stable_lgbm.get("diagnostic_weeks") == 1
    assert stable_lgbm.get("score_up_prob_mean") == 0.7
    assert stable_lgbm.get("score_downside_risk_mean") == 0.25
    assert stable_lgbm.get("score_style_fit_mean") == 0.8
    assert stable_lgbm.get("future_return_5d_mean") == 0.011
    assert stable_lgbm.get("future_return_10d_mean") == 0.015
    assert stable_lgbm.get("future_return_20d_mean") == 0.021


def test_attach_equal_weight_excess_metrics_adds_future_excess_fields() -> None:
    summary = {
        "trader": {
            "stable": {
                "signal_lgbm": {
                    "future_return_5d_mean": 0.030,
                    "future_return_10d_mean": 0.040,
                    "future_return_20d_mean": 0.060,
                }
            }
        }
    }
    experiments = {
        "baseline_equal_weight_candidate_pool": {
            "summary": {
                "trader": {
                    "stable": {
                        "signal": {
                            "future_return_5d_mean": 0.020,
                            "future_return_10d_mean": 0.025,
                            "future_return_20d_mean": 0.035,
                        }
                    }
                }
            }
        }
    }

    _attach_equal_weight_excess_metrics(summary=summary, experiments=experiments)

    signal = ((summary.get("trader") or {}).get("stable") or {}).get("signal_lgbm") or {}
    assert signal.get("future_excess_return_vs_equal_weight_5d_mean") == pytest.approx(0.01)
    assert signal.get("future_excess_return_vs_equal_weight_10d_mean") == pytest.approx(0.015)
    assert signal.get("future_excess_return_vs_equal_weight_20d_mean") == pytest.approx(0.025)


def test_build_lgbm_selector_override_from_manifest_keeps_same_batch_paths() -> None:
    manifest = {
        "_resolved_manifest_path": "runtime_data/stock_selection_lgbm_ranker/2026-03-25_lgbm_ranker_manifest__job_v5.json",
        "job_id": "job_v5",
        "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
        "feature_set_version": "stock_selection_features_v5",
        "label_family_version": "label_v7",
        "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        "train_window_months": 18,
        "models": [
            {"trader_type": "stable", "success": True, "model_path": "models/stock_selection_lgbm_ranker/stable__job_v5.pkl"},
            {"trader_type": "trend", "success": True, "model_path": "models/stock_selection_lgbm_ranker/trend__job_v5.pkl"},
            {"trader_type": "explorer", "success": False, "model_path": "models/stock_selection_lgbm_ranker/explorer__old.pkl"},
        ],
    }

    cfg = _build_lgbm_selector_override_from_manifest(manifest)

    assert cfg["lgbm_ranker_enabled"] is True
    assert cfg["lgbm_ranker_manifest_path"].endswith("job_v5.json")
    assert cfg["lgbm_ranker_binding_job_id"] == "job_v5"
    assert cfg["lgbm_ranker_binding_design_version"] == "stock_selection_lgbm_fix_lgbm_2_v1"
    assert cfg["lgbm_ranker_binding_training_profile_id"] == "stock_selection_lgbm_profile_18m_td84_msw_soft_v1"
    assert cfg["lgbm_ranker_binding_train_window_months"] == 18
    assert cfg["lgbm_ranker_model_paths"] == {
        "stable": "models/stock_selection_lgbm_ranker/stable__job_v5.pkl",
        "trend": "models/stock_selection_lgbm_ranker/trend__job_v5.pkl",
    }
