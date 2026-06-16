"""
文件路径：tests/unit/zservices/market_env/validation_report_test_helpers.py
文件名：validation_report_test_helpers.py
文件职责：
- 承接 MarketEnv 验证报告测试共用的数据构造与 pointer 写盘脚手架；
- 保持测试输入搭建逻辑集中，降低超大测试文件体积。
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd


def _build_index_daily(symbol: str, root: Path, *, turn_offset: float = 0.0) -> None:
    dates = pd.bdate_range("2025-01-02", periods=180)
    up = np.linspace(100.0 + turn_offset, 150.0 + turn_offset, 100)
    down = np.linspace(149.0 + turn_offset, 95.0 + turn_offset, 80)
    close = np.concatenate([up, down])
    frame = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "open": close * 0.995,
            "high": close * 1.005,
            "low": close * 0.99,
            "close": close,
            "volume": np.linspace(1_000_000, 1_500_000, len(close)),
        }
    )
    out_dir = root / "trad_data" / "unified" / "raw" / "index" / "daily"
    out_dir.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out_dir / f"{symbol}_daily.csv", index=False, encoding="utf-8")


def _build_index_minute_30m(symbol: str, root: Path) -> None:
    rows: list[dict[str, object]] = []
    for day in pd.bdate_range("2025-09-01", periods=8):
        values = [100.0, 101.0, 102.0, 101.0, 100.0, 99.0, 98.0, 97.0]
        for slot, close in zip(
            ["09:30", "10:00", "10:30", "11:00", "13:00", "13:30", "14:00", "14:30"],
            values,
            strict=True,
        ):
            rows.append(
                {
                    "ts_code": symbol,
                    "trade_time": f"{day.strftime('%Y-%m-%d')} {slot}:00",
                    "close": close,
                    "open": close,
                    "high": close + 1.0,
                    "low": close - 1.0,
                    "vol": 1.0,
                    "amount": 1000.0,
                }
            )
    out_dir = root / "trad_data" / "unified" / "raw" / "index" / "minute_30m"
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(out_dir / f"{symbol}_minute_30m.csv", index=False, encoding="utf-8")


def _build_facts_csv(symbol: str, root: Path, *, variant: str = "base") -> str:
    dates = pd.bdate_range("2025-01-02", periods=180)
    envs: list[str] = []
    trend_dirs: list[str] = []
    confidence: list[float] = []
    for idx, _ in enumerate(dates):
        if idx < 96:
            env = "trend_up"
            trend = "upward"
            conf = 0.88
        elif idx < 108:
            env = "neutral"
            trend = "sideways"
            conf = 0.42
        else:
            env = "trend_down"
            trend = "downward"
            conf = 0.84
        if variant == "divergent" and idx % 9 == 0:
            env = "high_volatility"
            trend = "sideways"
            conf = 0.51
        if variant == "low_conf_mixed":
            if idx in {20, 140}:
                env = "neutral"
                trend = "sideways"
                conf = 0.20
            elif 96 <= idx <= 108:
                conf = 0.20
        envs.append(env)
        trend_dirs.append(trend)
        confidence.append(conf)

    frame = pd.DataFrame(
        {
            "trade_date": dates.strftime("%Y-%m-%d"),
            "probability_top1_label": envs,
            "market_trend_direction": trend_dirs,
            "market_env_confidence": confidence,
            "market_env_probability_distribution_json": [
                json.dumps(
                    {
                        env: float(conf),
                        "neutral": float(max(0.0, 1.0 - conf) * 0.6),
                        "trend_down": float(max(0.0, 1.0 - conf) * 0.4),
                    },
                    ensure_ascii=False,
                )
                for env, conf in zip(envs, confidence, strict=True)
            ],
            "market_volatility_state": [
                "medium" if idx % 11 == 0 else "low"
                for idx, _ in enumerate(dates)
            ],
            "drawdown_from_60d_high": np.linspace(-0.02, -0.16, len(dates)),
            "rally_from_60d_low": np.linspace(0.12, 0.01, len(dates)),
        }
    )
    out_dir = root / "runtime_data" / "market_env_daily_facts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"market_env_daily_facts__{symbol}__demo.csv"
    frame.to_csv(out_path, index=False, encoding="utf-8")
    return str(out_path).replace("\\", "/")


def _write_facts_csv_from_frame(root: Path, symbol: str, frame: pd.DataFrame) -> str:
    out_dir = root / "runtime_data" / "market_env_daily_facts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"market_env_daily_facts__{symbol}__demo.csv"
    frame.to_csv(out_path, index=False, encoding="utf-8")
    return str(out_path).replace("\\", "/")


def _build_low_confidence_boundary_candidate_facts(*, keep_single_narrowable_row: bool) -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=8)
    base_distribution = {
        "low_volatility": 0.34,
        "trend_down": 0.33,
        "neutral": 0.12,
        "trend_up": 0.11,
        "high_volatility": 0.10,
    }
    narrowed_distribution = {
        "low_volatility": 0.40,
        "trend_down": 0.34,
        "neutral": 0.10,
        "trend_up": 0.09,
        "high_volatility": 0.07,
    }
    distributions = [base_distribution for _ in dates]
    confidences = [0.20 for _ in dates]
    if keep_single_narrowable_row:
        distributions[1] = narrowed_distribution
        confidences = [0.20, 0.20, *[0.50 for _ in range(6)]]
    return pd.DataFrame(
        {
            "trade_date": dates.strftime("%Y-%m-%d"),
            "market_env_probability_distribution_json": [
                json.dumps(distribution, ensure_ascii=False)
                for distribution in distributions
            ],
            "market_env_confidence": confidences,
            "market_volatility_state": ["medium" for _ in dates],
            "market_trend_direction": ["downward" for _ in dates],
            "semantic_proxy_environment": ["trend_down" for _ in dates],
        }
    )


def _prepare_custom_pointer_copy(
    root: Path,
    *,
    relative_path: str = "runtime_data/test/market_env_daily_facts_last__v5.json",
) -> Path:
    default_pointer = root / "runtime_data" / "market_env_daily_facts_last.json"
    custom_pointer = root / Path(relative_path)
    custom_pointer.parent.mkdir(parents=True, exist_ok=True)
    custom_pointer.write_text(default_pointer.read_text(encoding="utf-8"), encoding="utf-8")
    default_pointer.write_text(
        json.dumps({"status": "ready", "files_by_index_symbol": {}}, ensure_ascii=False),
        encoding="utf-8",
    )
    return custom_pointer


def _write_pointer(
    root: Path,
    files_by_symbol: dict[str, str],
    *,
    feature_profile: str = "index_core_v2",
    feature_count: int = 12,
) -> None:
    payload = {
        "status": "ready",
        "model_version_id": "demo_market_env_model",
        "lookback_days": 120,
        "model_feature_profile": feature_profile,
        "model_feature_count": feature_count,
        "files_by_index_symbol": {
            symbol: {
                "status": "ready",
                "coverage_ready": True,
                "path": path,
                "trade_date_min": "2025-01-02",
                "trade_date_max": "2025-09-10",
                "row_count": 180,
            }
            for symbol, path in files_by_symbol.items()
        },
    }
    pointer = root / "runtime_data" / "market_env_daily_facts_last.json"
    pointer.parent.mkdir(parents=True, exist_ok=True)
    pointer.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _prepare_single_index_demo_pointer(
    root: Path,
    *,
    symbol: str,
    turn_offset: float = 0.0,
    variant: str = "base",
    feature_profile: str = "index_core_v2",
    feature_count: int = 12,
) -> str:
    _build_index_daily(symbol, root, turn_offset=turn_offset)
    facts_path = _build_facts_csv(symbol, root, variant=variant)
    _write_pointer(
        root,
        {symbol: facts_path},
        feature_profile=feature_profile,
        feature_count=feature_count,
    )
    return facts_path


def _prepare_low_confidence_boundary_candidate_pointer(
    root: Path,
    *,
    symbol: str = "000300.SH",
    keep_single_narrowable_row: bool,
) -> str:
    facts = _build_low_confidence_boundary_candidate_facts(
        keep_single_narrowable_row=keep_single_narrowable_row
    )
    facts_path = _write_facts_csv_from_frame(root, symbol, facts)
    _write_pointer(root, {symbol: facts_path})
    return facts_path


def _build_low_volatility_shadow_candidate_daily_rows_frame() -> pd.DataFrame:
    dates = pd.bdate_range("2025-01-02", periods=6)
    return pd.DataFrame(
        {
            "trade_date": dates,
            "close": [10.0, 10.1, 10.2, 10.15, 10.3, 10.25],
            "probability_top1_label": ["low_volatility"] * 6,
            "semantic_proxy_environment": [
                "low_volatility",
                "trend_up",
                "neutral",
                "trend_down",
                "low_volatility",
                "high_volatility",
            ],
            "market_env_confidence": [0.80, 0.70, 0.20, 0.75, 0.82, 0.40],
            "market_volatility_state": ["low", "low", "medium", "low", "low", "high"],
            "market_trend_direction": [
                "sideways",
                "upward",
                "sideways",
                "downward",
                "sideways",
                "sideways",
            ],
            "future_5d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_10d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_20d_return": [0.01, 0.02, -0.01, -0.02, 0.0, -0.03],
            "future_5d_max_drawdown": [-0.01] * 6,
            "future_10d_max_drawdown": [-0.02] * 6,
            "future_20d_max_drawdown": [-0.03] * 6,
            "future_5d_volatility": [0.01] * 6,
            "future_10d_volatility": [0.01] * 6,
            "future_20d_volatility": [0.01] * 6,
        }
    )


def _build_low_volatility_shadow_candidate_history_rows() -> list[dict[str, object]]:
    return [
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-02",
            "shadow_candidate_label": "true_low_volatility_readonly_candidate",
            "low_confidence": False,
            "market_volatility_state": "low",
            "turn_overlap": False,
            "future_5d_return_validation_only": 0.01,
            "future_20d_return_validation_only": 0.03,
            "future_20d_max_drawdown_validation_only": -0.02,
        },
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-03",
            "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
            "low_confidence": True,
            "market_volatility_state": "medium",
            "turn_overlap": True,
            "future_5d_return_validation_only": -0.01,
            "future_20d_return_validation_only": -0.02,
            "future_20d_max_drawdown_validation_only": -0.06,
        },
        {
            "index_symbol": "000300.SH",
            "trade_date": "2025-01-06",
            "shadow_candidate_label": "low_volatility_trend_context_readonly_candidate",
            "low_confidence": False,
            "market_volatility_state": "low",
            "turn_overlap": False,
            "future_5d_return_validation_only": 0.02,
            "future_20d_return_validation_only": 0.04,
            "future_20d_max_drawdown_validation_only": -0.03,
        },
    ]


def _build_low_volatility_shadow_candidate_research_report() -> dict[str, object]:
    return {
        "run_id": "demo_run",
        "status": "ok",
        "low_volatility_shadow_candidate_daily_rows_review": {
            "candidate_label_version": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version": "market_env_confidence_calibration_candidate_v1_readonly",
            "row_count_total": 3,
            "candidate_label_distribution": {
                "true_low_volatility_readonly_candidate": 1,
                "low_volatility_boundary_uncertain_readonly_candidate": 1,
                "low_volatility_trend_context_readonly_candidate": 1,
            },
            "classification_uses_future_data": False,
            "future_fields_usage": "validation_only_not_classification",
            "rows": [
                {
                    "index_symbol": "000300.SH",
                    "trade_date": "2025-01-02",
                    "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                    "semantic_proxy_environment": "low_volatility",
                    "taxonomy_class": "true_low_volatility_low_amplitude",
                    "market_env_confidence": 0.8,
                    "market_volatility_state": "low",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "reason_codes": ["true_low_volatility_rule"],
                    "future_20d_return_validation_only": 0.03,
                    "future_20d_max_drawdown_validation_only": -0.02,
                },
                {
                    "index_symbol": "000905.SH",
                    "trade_date": "2025-01-04",
                    "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                    "semantic_proxy_environment": "low_volatility",
                    "taxonomy_class": "true_low_volatility_low_amplitude",
                    "market_env_confidence": 0.7,
                    "market_volatility_state": "low",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "low_confidence": False,
                    "reason_codes": ["true_low_volatility_rule"],
                    "future_20d_return_validation_only": -0.01,
                    "future_20d_max_drawdown_validation_only": -0.04,
                },
                {
                    "index_symbol": "000300.SH",
                    "trade_date": "2025-01-03",
                    "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                    "semantic_proxy_environment": "neutral",
                    "taxonomy_class": "neutral_chop_boundary",
                    "market_env_confidence": 0.2,
                    "market_volatility_state": "medium",
                    "market_trend_direction": "sideways",
                    "turn_overlap": True,
                    "low_confidence": True,
                    "reason_codes": ["low_confidence", "medium_volatility"],
                    "future_20d_return_validation_only": -0.02,
                    "future_20d_max_drawdown_validation_only": -0.06,
                },
                {
                    "index_symbol": "000905.SH",
                    "trade_date": "2025-01-05",
                    "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                    "semantic_proxy_environment": "neutral",
                    "taxonomy_class": "neutral_chop_boundary",
                    "market_env_confidence": 0.3,
                    "market_volatility_state": "medium",
                    "market_trend_direction": "sideways",
                    "turn_overlap": False,
                    "low_confidence": True,
                    "reason_codes": ["semantic_mismatch", "medium_volatility"],
                    "future_20d_return_validation_only": 0.06,
                    "future_20d_max_drawdown_validation_only": -0.03,
                },
            ],
        },
        "low_volatility_shadow_candidate_history_validation_review": {
            "status": "candidate_separation_observed_readonly",
            "candidate_label_delta_summary": {
                "true_vs_boundary_future_20d_return_mean_delta": 0.05,
            },
            "validation_verdict": {
                "ready_for_formal_promotion": False,
                "ready_for_next_shadow_artifact_review": True,
                "support_conditions": [
                    {
                        "condition_id": "boundary_uncertain_has_at_least_true_low_turn_overlap",
                        "current_status": "fail",
                    }
                ],
            },
            "windows": [],
            "calendar_year_rows": [
                {
                    "window_id": "2025",
                    "sample_count": 2,
                    "candidate_metrics": [
                        {
                            "shadow_candidate_label": "true_low_volatility_readonly_candidate",
                            "sample_count": 1,
                            "future_20d_return_mean": -0.01,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                        {
                            "shadow_candidate_label": "low_volatility_boundary_uncertain_readonly_candidate",
                            "sample_count": 1,
                            "future_20d_return_mean": 0.02,
                            "future_20d_max_drawdown_mean": -0.03,
                        },
                    ],
                }
            ],
            "turn_window_rows": [],
        },
    }


def _build_confidence_traceability_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "market_env_confidence": [0.3, 0.8],
            "market_env_prediction_source": ["model_predict_proba", "fallback_prediction"],
            "market_env_probability_distribution_json": [
                '{"neutral": 0.3, "trend_up": 0.7}',
                '{"neutral": 1.0}',
            ],
        }
    )


def _build_flat_probability_distribution_shape_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "market_env_confidence": [0.31, 0.32, 0.33, 0.34, 0.0],
            "market_env_prediction_source": [
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
                "fallback_error_default",
            ],
            "market_env_probability_distribution_json": [
                '{"neutral": 0.34, "trend_up": 0.33, "low_volatility": 0.33}',
                '{"neutral": 0.35, "trend_up": 0.33, "low_volatility": 0.32}',
                '{"neutral": 0.34, "trend_down": 0.33, "low_volatility": 0.33}',
                '{"neutral": 0.36, "trend_up": 0.32, "low_volatility": 0.32}',
                "{}",
            ],
            "probability_top1_label": [
                "low_volatility",
                "low_volatility",
                "neutral",
                "low_volatility",
                "unknown",
            ],
            "semantic_proxy_environment": [
                "neutral",
                "neutral",
                "neutral",
                "trend_up",
                "unknown",
            ],
        }
    )


def _build_axis_probability_frame(*, variant: str) -> pd.DataFrame:
    if variant == "combination":
        rows = [
            (
                0.80,
                '{"trend_up": 0.30, "high_volatility": 0.29, "trend_down": 0.10, "neutral": 0.05, "low_volatility": 0.01}',
            ),
            (
                0.82,
                '{"trend_down": 0.31, "low_volatility": 0.30, "trend_up": 0.09, "neutral": 0.05, "high_volatility": 0.01}',
            ),
            (
                0.30,
                '{"neutral": 0.34, "trend_up": 0.33, "trend_down": 0.32, "high_volatility": 0.006, "low_volatility": 0.004}',
            ),
        ]
    elif variant == "formal_migration":
        rows = [
            (
                0.80,
                '{"high_volatility": 0.55, "trend_up": 0.21, "trend_down": 0.20, "neutral": 0.01, "low_volatility": 0.03}',
            ),
            (
                0.82,
                '{"trend_down": 0.55, "low_volatility": 0.25, "trend_up": 0.05, "neutral": 0.05, "high_volatility": 0.10}',
            ),
            (
                0.30,
                '{"neutral": 0.34, "trend_up": 0.33, "trend_down": 0.32, "high_volatility": 0.006, "low_volatility": 0.004}',
            ),
        ]
    else:
        raise ValueError(f"unknown axis probability frame variant: {variant}")
    return pd.DataFrame(
        {
            "market_env_confidence": [row[0] for row in rows],
            "market_env_probability_distribution_json": [row[1] for row in rows],
        }
    )


def _build_direction_axis_shadow_candidate_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2026-01-01", periods=8, freq="D"),
            "close": [10.0, 10.5, 11.0, 11.6, 12.2, 12.7, 13.2, 13.8],
            "market_env_prediction_source": ["model_predict_proba"] * 8,
            "market_env_prob_trend_up": [0.20, 0.20, 0.20, 0.20, 0.65, 0.66, 0.67, 0.68],
            "market_env_prob_trend_down": [0.60, 0.60, 0.60, 0.60, 0.20, 0.20, 0.20, 0.20],
            "market_env_prob_neutral": [0.20, 0.20, 0.20, 0.20, 0.15, 0.14, 0.13, 0.12],
            "future_5d_return": [0.03, 0.025, 0.02, 0.015, 0.01, np.nan, np.nan, np.nan],
            "future_10d_return": [np.nan] * 8,
            "future_20d_return": [np.nan] * 8,
        }
    )


def _build_confidence_improvement_feasibility_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.date_range("2026-01-01", periods=8, freq="D"),
            "close": [10.0, 10.4, 10.9, 11.3, 11.8, 12.2, 12.7, 13.1],
            "market_env_prediction_source": ["model_predict_proba"] * 8,
            "market_env_prob_trend_up": [0.50, 0.51, 0.52, 0.50, 0.51, 0.52, 0.50, 0.51],
            "market_env_prob_trend_down": [0.30, 0.29, 0.28, 0.30, 0.29, 0.28, 0.30, 0.29],
            "market_env_prob_neutral": [0.20, 0.20, 0.20, 0.20, 0.20, 0.20, 0.20, 0.20],
            "market_env_axis_combined_confidence": [0.42, 0.45, 0.48, 0.50, 0.43, 0.47, 0.49, 0.51],
            "market_env_direction_confidence": [0.42, 0.45, 0.48, 0.50, 0.43, 0.47, 0.49, 0.51],
            "market_env_volatility_confidence": [0.78, 0.79, 0.80, 0.81, 0.78, 0.79, 0.80, 0.81],
            "market_env_direction_top2_margin": [0.04, 0.05, 0.06, 0.08, 0.04, 0.05, 0.06, 0.08],
            "future_20d_return": [-0.03, -0.025, -0.021, -0.024, -0.03, -0.025, -0.021, -0.024],
        }
    )


def _build_low_volatility_trend_down_neutral_boundary_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "probability_top1_label": ["low_volatility", "trend_down", "neutral"],
            "semantic_proxy_environment": ["neutral", "high_volatility", "neutral"],
            "market_env_confidence": [0.31, 0.32, 0.80],
            "market_env_prediction_source": [
                "model_predict_proba",
                "model_predict_proba",
                "model_predict_proba",
            ],
            "market_env_probability_distribution_json": [
                '{"low_volatility": 0.34, "trend_down": 0.33, "neutral": 0.33}',
                '{"trend_down": 0.35, "low_volatility": 0.34, "neutral": 0.31}',
                '{"trend_up": 0.7, "neutral": 0.2, "low_volatility": 0.1}',
            ],
            "market_volatility_state": ["medium", "high", "low"],
            "market_trend_direction": ["sideways", "downward", "sideways"],
            "drawdown_from_60d_high": [-0.08, -0.18, -0.02],
            "rally_from_60d_low": [0.04, 0.01, 0.08],
            "rsi_5d_change": [-3.0, -5.0, 1.0],
        }
    )


def _build_low_volatility_boundary_feature_expression_report() -> dict[str, object]:
    return {
        "low_volatility_trend_down_neutral_boundary_review": {
            "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
            "status": "candidate_observing",
            "source_traceability_status": "complete",
            "boundary_rows": [
                {
                    "boundary_family": "low_volatility_vs_trend_down",
                    "profile": {
                        "sample_count": 10,
                        "drawdown_from_60d_high_mean": -0.08,
                        "rally_from_60d_low_mean": 0.02,
                        "rsi_5d_change_mean": -1.2,
                        "market_trend_strength_mean": 0.36,
                        "volatility_percentile_mean": 0.47,
                        "volatility_ratio_mean": 0.88,
                        "top2_margin_mean": 0.04,
                    },
                },
                {
                    "boundary_family": "low_volatility_vs_neutral",
                    "profile": {
                        "sample_count": 8,
                        "drawdown_from_60d_high_mean": -0.02,
                        "rally_from_60d_low_mean": 0.11,
                        "rsi_5d_change_mean": 0.3,
                        "market_trend_strength_mean": 0.39,
                        "volatility_percentile_mean": 0.40,
                        "volatility_ratio_mean": 0.91,
                        "top2_margin_mean": 0.05,
                    },
                },
            ],
        }
    }


def _build_low_volatility_trend_label_boundary_repair_plan_report() -> dict[str, object]:
    return {
        "low_volatility_trend_down_neutral_boundary_review": {
            "review_version": "low_volatility_trend_down_neutral_boundary_review_v1",
            "status": "candidate_observing",
            "boundary_rows": [
                {
                    "boundary_family": "low_volatility_vs_trend_down",
                    "profile": {
                        "sample_count": 12,
                        "market_trend_direction_distribution": {"downward": 10, "sideways": 2},
                        "rsi_5d_change_mean": -1.4,
                        "drawdown_from_60d_high_mean": -0.07,
                        "semantic_mismatch_rate": 0.8,
                        "low_confidence_rate": 0.9,
                    },
                },
                {
                    "boundary_family": "low_volatility_vs_neutral",
                    "profile": {
                        "sample_count": 8,
                        "market_trend_direction_distribution": {"upward": 7, "sideways": 1},
                        "rally_from_60d_low_mean": 0.11,
                        "drawdown_from_60d_high_mean": -0.02,
                        "semantic_mismatch_rate": 0.75,
                        "low_confidence_rate": 0.88,
                    },
                },
            ],
        },
        "low_volatility_boundary_feature_expression_review": {
            "review_version": "low_volatility_boundary_feature_expression_review_v1",
            "status": "candidate_observing",
            "recommended_expression_focus": "trend_axis",
        },
    }


def _build_low_volatility_downtrend_boundary_shadow_replay_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07"]
            ),
            "probability_top1_label": [
                "low_volatility",
                "low_volatility",
                "low_volatility",
                "neutral",
            ],
            "semantic_proxy_environment": ["trend_down", "trend_down", "neutral", "neutral"],
            "market_env_confidence": [0.31, 0.32, 0.34, 0.35],
            "market_env_prediction_source": ["model_predict_proba"] * 4,
            "market_env_probability_distribution_json": [
                '{"low_volatility": 0.34, "trend_down": 0.33, "neutral": 0.33}',
                '{"trend_down": 0.35, "low_volatility": 0.34, "neutral": 0.31}',
                '{"low_volatility": 0.34, "neutral": 0.33, "trend_down": 0.33}',
                '{"neutral": 0.35, "low_volatility": 0.34, "trend_down": 0.31}',
            ],
            "market_volatility_state": ["medium", "medium", "low", "low"],
            "market_trend_direction": ["downward", "downward", "upward", "upward"],
            "future_20d_return": [-0.05, -0.03, 0.02, 0.04],
            "future_20d_max_drawdown": [-0.08, -0.07, -0.03, -0.02],
        }
    )


def _build_low_volatility_downtrend_boundary_shadow_replay_report() -> dict[str, object]:
    return {
        "low_volatility_trend_label_boundary_repair_plan_review": {
            "review_version": "low_volatility_trend_label_boundary_repair_plan_review_v1",
            "status": "candidate_plan_ready",
            "recommended_boundary_action": "prioritize_downtrend_low_volatility_boundary",
        }
    }


def _build_location_axis_standalone_validation_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_date": pd.to_datetime(
                ["2025-01-02", "2025-01-03", "2025-01-06", "2025-01-07", "2025-01-08"]
            ),
            "drawdown_from_60d_high": [-0.01, -0.10, -0.05, -0.04, -0.06],
            "rally_from_60d_low": [0.12, 0.05, 0.10, 0.01, 0.05],
            "future_20d_return": [-0.03, 0.04, 0.05, -0.02, 0.01],
            "future_20d_max_drawdown": [-0.07, -0.03, -0.02, -0.06, -0.04],
            "probability_top1_label": [
                "trend_up",
                "trend_down",
                "neutral",
                "low_volatility",
                "neutral",
            ],
            "market_trend_direction": ["upward", "downward", "upward", "sideways", "sideways"],
            "market_volatility_state": ["medium", "high", "low", "low", "medium"],
        }
    )


def _build_location_axis_stability_frame(
    symbol: str,
    *,
    year: int,
    target_return: float,
) -> pd.DataFrame:
    rows: list[dict[str, object]] = []
    dates = pd.bdate_range(f"{year}-01-02", periods=50)
    for idx, day in enumerate(dates):
        is_target = idx < 25
        rows.append(
            {
                "trade_date": day,
                "drawdown_from_60d_high": -0.10 if is_target else -0.02,
                "rally_from_60d_low": 0.05 if is_target else 0.10,
                "future_20d_return": target_return if is_target else 0.01,
                "future_20d_max_drawdown": -0.06 if is_target else -0.04,
                "probability_top1_label": "trend_down" if is_target else "trend_up",
                "market_trend_direction": "downward" if is_target else "upward",
                "market_volatility_state": "medium",
                "index_symbol": symbol,
            }
        )
    return pd.DataFrame(rows)


def _build_location_axis_rl_observation_contract_precheck_report() -> dict[str, object]:
    return {
        "location_axis_standalone_validation_review": {
            "review_version": "location_axis_standalone_validation_review_v1",
            "status": "candidate_observing",
            "sample_count_total": 3346,
            "stability_read": {
                "stable_across_index": True,
                "stable_across_year": True,
                "blocker_reasons": [],
            },
        },
        "market_env_axis_accuracy_priority_review": {
            "review_version": "market_env_axis_accuracy_priority_review_v1",
            "axis_rows": [
                {
                    "axis_id": "location_axis",
                    "rl_candidate_readiness": "research_only_needs_rl_ablation_or_contract",
                }
            ],
        },
        "axis_observation_candidate_spec_review": {
            "review_version": "axis_observation_candidate_spec_review_v1",
            "candidate_axis_rows": [
                {
                    "axis_id": "location_axis",
                    "observation_candidate_status": "blocked_research_only",
                }
            ],
        },
    }


def _build_rl_observation_probability_candidate_export_report(
    schema_precheck: dict[str, object],
) -> dict[str, object]:
    return {
        "run_id": "demo_run",
        "probability_market_unification_migration_audit_review": {
            "formal_consumer_migration_and_label_deletion_design": {
                "rl_observation_probability_schema_precheck": schema_precheck
            }
        },
        "market_env_probability_observation_candidate_rows_review": {
            "coverage_read": {
                "row_count_total": 2,
                "parsed_probability_count": 2,
                "probability_distribution_available_rate": 1.0,
            },
            "sample_rows": [
                {
                    "index_symbol": "000001.SH",
                    "trade_date": "2026-05-06",
                    "probability_distribution": {
                        "high_volatility": 0.20,
                        "low_volatility": 0.10,
                        "trend_up": 0.40,
                        "trend_down": 0.15,
                        "neutral": 0.15,
                    },
                    "probability_shape": {
                        "top1_probability": 0.40,
                        "top2_margin": 0.20,
                        "normalized_entropy": 0.80,
                    },
                    "five_axis_candidate_facts": {
                        "confidence_stability_axis": {"market_env_confidence": 0.65},
                        "trend_axis": {"market_trend_direction": "upward"},
                        "volatility_axis": {"market_volatility_state": "medium"},
                        "location_axis": {
                            "drawdown_from_60d_high": -0.05,
                            "rally_from_60d_low": 0.12,
                        },
                    },
                    "legacy_label_for_comparison_only": {
                        "legacy_label_readonly": "trend_up",
                        "legacy_label_must_not_be_primary_input": True,
                    },
                }
            ],
        },
    }


def _build_rl_observation_probability_ablation_design_report(
    schema_precheck: dict[str, object],
) -> dict[str, object]:
    return {
        "probability_market_unification_migration_audit_review": {
            "review_version": "probability_market_unification_migration_audit_review_v1",
            "formal_consumer_migration_and_label_deletion_design": {
                "rl_observation_probability_schema_precheck": schema_precheck
            },
        },
        "market_env_probability_observation_candidate_rows_review": {
            "review_version": "market_env_probability_observation_candidate_rows_review_v1",
            "coverage_read": {
                "row_count_total": 100,
                "parsed_probability_count": 98,
                "probability_distribution_available_rate": 0.98,
            },
        },
    }


def _build_rl_observation_probability_ablation_readout_report(
    design: dict[str, object],
) -> dict[str, object]:
    return {
        "rl_observation_probability_vs_legacy_offline_ablation_design_review": design,
        "market_env_probability_vs_label_offline_ablation_readout_review": {
            "review_version": "market_env_probability_vs_label_offline_ablation_readout_review_v1",
            "status": "readout_ready",
            "baseline_label_metrics": {
                "sample_count": 100,
                "semantic_mismatch_rate": 0.30,
                "short_run_le_2d_rate": 0.20,
                "flip_rate": 0.10,
            },
            "candidate_probability_metrics": {
                "sample_count": 98,
                "semantic_mismatch_rate": 0.25,
                "short_run_le_2d_rate": 0.18,
                "flip_rate": 0.09,
                "top2_margin_mean": 0.12,
            },
            "metric_delta_rows": [
                {
                    "metric_id": "semantic_mismatch_rate",
                    "axis_id": "trend_axis",
                    "candidate_improved": True,
                }
            ],
            "by_index": [{"index_symbol": "000001.SH", "status": "readout_ready"}],
            "verdict": {"proceed_to_isolated_offline_experiment": True},
        },
    }


def _build_low_volatility_downtrend_annual_reversal_rootcause_report() -> dict[str, object]:
    return {
        "low_volatility_downtrend_boundary_shadow_replay_review": {
            "review_version": "low_volatility_downtrend_boundary_shadow_replay_review_v1",
            "status": "shadow_replay_ready",
            "calendar_year_rows": [
                {
                    "window_id": "2024",
                    "window_type": "calendar_year",
                    "candidate_metrics": [
                        {
                            "shadow_candidate_id": "downtrend_low_volatility_boundary_readonly",
                            "sample_count": 80,
                            "future_20d_return_mean": 0.03,
                            "future_20d_return_median": -0.01,
                            "future_20d_negative_return_rate": 0.60,
                            "future_20d_max_drawdown_mean": -0.08,
                        },
                        {
                            "shadow_candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                            "sample_count": 60,
                            "future_20d_return_mean": -0.01,
                            "future_20d_return_median": -0.01,
                            "future_20d_negative_return_rate": 0.50,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                    ],
                }
            ],
            "recent_window_rows": [
                {
                    "window_id": "latest_120_boundary_rows",
                    "window_type": "row_count_window",
                    "candidate_metrics": [
                        {
                            "shadow_candidate_id": "downtrend_low_volatility_boundary_readonly",
                            "sample_count": 11,
                            "future_20d_return_mean": 0.05,
                            "future_20d_return_median": 0.04,
                            "future_20d_negative_return_rate": 0.09,
                            "future_20d_max_drawdown_mean": -0.03,
                        },
                        {
                            "shadow_candidate_id": "rebound_or_calm_neutral_low_volatility_boundary_readonly",
                            "sample_count": 109,
                            "future_20d_return_mean": 0.02,
                            "future_20d_return_median": 0.02,
                            "future_20d_negative_return_rate": 0.30,
                            "future_20d_max_drawdown_mean": -0.04,
                        },
                    ],
                }
            ],
        }
    }


def _build_market_env_shadow_training_manifest_report() -> dict[str, object]:
    return {
        "run_id": "demo_shadow_run",
        "status": "ok",
        "market_env_shadow_training_spec_review": {
            "review_version": "market_env_shadow_training_spec_review_v1",
            "shadow_training_spec": {
                "spec_version": "market_env_shadow_training_spec_v1_readonly",
                "training_run_allowed_now": False,
                "trigger_policy": "manual_explicit_approval_required",
                "window_policy": {"candidate_window_days": 730},
                "candidate_versions": {
                    "candidate_label_version": "market_env_low_volatility_rebuild_candidate_v1_readonly",
                    "candidate_feature_profile": "market_env_axis_repair_profile_v1_readonly",
                    "confidence_calibration_version": "market_env_confidence_calibration_candidate_v1_readonly",
                    "candidate_manifest_schema_version": "market_env_shadow_training_manifest_v1_readonly",
                },
                "model_should_learn": ["axis_aware_market_environment_candidate"],
                "model_must_not_learn": ["trading_profit_as_market_env_training_target"],
            },
            "data_isolation_policy": {
                "write_policy": "no_write_in_spec_review",
                "research_or_shadow_only_root_draft": "runtime_data/tmp/market_env_shadow_training/",
                "must_not_write_paths": [
                    "runtime_data/market_env_training_history.json",
                    "runtime_data/market_env_model_active_pointer.json",
                ],
                "formal_data_pollution_guard": ["candidate artifacts must stay under tmp"],
            },
            "candidate_artifact_contract": {
                "candidate_latest_path_draft": (
                    "runtime_data/tmp/market_env_shadow_training/"
                    "market_env_shadow_training_manifest_last.json"
                ),
                "candidate_history_dir_draft": "runtime_data/tmp/market_env_shadow_training/history/",
                "candidate_model_path_draft": (
                    "runtime_data/tmp/market_env_shadow_training/models/{run_id}/model.pkl"
                ),
                "candidate_manifest_fields": ["candidate_model_version"],
            },
            "shadow_validation_plan": {
                "plan_version": "market_env_shadow_training_validation_plan_v1_readonly",
                "safety_metrics": ["active_pointer_unchanged"],
            },
            "readiness": {
                "ready_for_training_run": False,
                "ready_for_candidate_artifact_write": False,
                "ready_for_formal_promotion": False,
                "blocking_reason": "spec_only",
            },
        },
    }


def _build_low_volatility_shadow_candidate_daily_rows_report() -> dict[str, object]:
    return {
        "low_volatility_rebuild_candidate_spec_review": {
            "candidate_label_version_draft": "market_env_low_volatility_rebuild_candidate_v1_readonly",
            "confidence_calibration_version_draft": "market_env_confidence_calibration_candidate_v1_readonly",
        }
    }


def _build_semantic_mismatch_fact_profile_frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "market_trend_strength": [0.01, 0.02, 0.03, 0.04],
            "market_env_confidence": [0.20, 0.50, 0.25, 0.60],
            "market_volatility_state": ["medium", "medium", "low", "low"],
            "drawdown_from_60d_high": [-0.02, -0.025, -0.02, -0.01],
            "rally_from_60d_low": [0.08, 0.06, 0.03, 0.02],
            "rsi_5d_change": [9.0, 3.0, 10.0, 2.0],
        }
    )


def _build_semantic_mismatch_fact_profile_inputs() -> tuple[
    pd.DataFrame,
    pd.Series,
    pd.Series,
    pd.Series,
    pd.Series,
]:
    return (
        _build_semantic_mismatch_fact_profile_frame(),
        pd.Series(["low_volatility"] * 4),
        pd.Series(["neutral"] * 4),
        pd.Series([True, False, True, False]),
        pd.Series([False, True, False, False]),
    )


def _write_probability_top1_only_facts_csv(root: Path) -> Path:
    facts_path = root / "facts.csv"
    facts_path.write_text(
        "trade_date,market_env_probability_distribution_json\n"
        '2026-03-14,"{""high_volatility"":0.05,""low_volatility"":0.10,""trend_up"":0.70,""trend_down"":0.05,""neutral"":0.10}"\n'
        "2026-03-15,\n",
        encoding="utf-8",
    )
    return facts_path


def _write_invalid_ohlcv_daily_csv(root: Path, symbol: str) -> None:
    out_dir = root / "trad_data" / "unified" / "raw" / "index" / "daily"
    out_dir.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(
        {
            "date": ["2025-01-01", "2025-01-02", "2025-01-03"],
            "open": [np.nan, 100.0, 101.0],
            "high": [np.nan, 101.0, 102.0],
            "low": [np.nan, 99.0, 100.0],
            "close": [10.0, 100.5, 101.5],
            "volume": [np.nan, 1_000_000, 1_100_000],
        }
    ).to_csv(out_dir / f"{symbol}_daily.csv", index=False, encoding="utf-8")
