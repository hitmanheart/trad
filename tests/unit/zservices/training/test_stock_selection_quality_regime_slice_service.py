"""
文件路径：tests/unit/zservices/training/test_stock_selection_quality_regime_slice_service.py
文件名：test_stock_selection_quality_regime_slice_service.py
文件职责：验证 ICIR 市场环境切片服务的最小契约，避免不同市场环境表现被混成一条线。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity
from zservices.training.stock_selection_quality_regime_slice_service import (
    generate_stock_selection_quality_regime_slice,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def _require_string_rows(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


def test_generate_stock_selection_quality_regime_slice_reads_market_env_and_dedupes(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"

    csv_path = runtime_dir / "market_env_daily_facts" / "market_env_daily_facts__000001.SH__demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(
        "trade_date,market_env_probability_distribution_json\n"
        '2026-03-14,"{""high_volatility"":0.05,""low_volatility"":0.15,""trend_up"":0.65,""trend_down"":0.05,""neutral"":0.10}"\n'
        '2026-03-21,"{""high_volatility"":0.15,""low_volatility"":0.05,""trend_up"":0.05,""trend_down"":0.65,""neutral"":0.10}"\n',
        encoding="utf-8",
    )
    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {
            "status": "ready",
            "files_by_index_symbol": {"000001.SH": {"path": str(csv_path.as_posix())}},
        },
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__candidate_live_old.json",
        {
            "generated_at": "2026-03-14T10:00:00Z",
            "as_of_date": "2026-03-14",
            "window_end": "2026-03-14",
            "source": "stock_selection_history_live_scores",
            "execution_mode": "live_selector_history_topk_posterior",
            "feature_set_version": "stock_selection_history_live_scores",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"5d": {"rank_ic_mean": 0.1, "ic_ir": 1.0, "positive_rate": 0.6, "coverage": 0.9, "sample_days": 5}},
                    "decile_spread_by_horizon": {"5d": {"spread": 0.03}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": 0.02, "q10_return": -0.01, "max_loss": -0.05}},
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__candidate_live_new.json",
        {
            "generated_at": "2026-03-14T12:00:00Z",
            "as_of_date": "2026-03-14",
            "window_end": "2026-03-14",
            "source": "stock_selection_history_live_scores",
            "execution_mode": "live_selector_history_topk_posterior",
            "design_version": "stock_selection_quality_service_v2_same_day_adjusted_ohlc",
            "feature_set_version": "stock_selection_history_live_scores",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "metadata": {
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "derived_readout_eligible": True,
                "score_semantics": "formal_selector_final_score",
            },
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"5d": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "positive_rate": 0.7, "coverage": 1.0, "sample_days": 6}},
                    "decile_spread_by_horizon": {"5d": {"spread": 0.05}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": 0.03, "q10_return": -0.01, "max_loss": -0.04}},
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-03-21_stock_selection_quality__training_runtime.json",
        {
            "generated_at": "2026-03-21T12:00:00Z",
            "as_of_date": "2026-03-21",
            "window_end": "2026-03-21",
            "source": "ssot_cross_section_ranker_groups",
            "execution_mode": "training_runtime",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"5d": {"rank_ic_mean": -0.1, "ic_ir": -1.0, "positive_rate": 0.3, "coverage": 0.8, "sample_days": 4}},
                    "decile_spread_by_horizon": {"5d": {"spread": -0.02}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": -0.01, "q10_return": -0.04, "max_loss": -0.08}},
                }
            },
        },
    )
    _write_json(
        history_dir / "2026-03-21_stock_selection_quality__diagnostic.json",
        {
            "generated_at": "2026-03-21T13:00:00Z",
            "as_of_date": "2026-03-21",
            "window_end": "2026-03-21",
            "source": "training_manifest_full_features",
            "execution_mode": "training_manifest_replay",
            "feature_set_version": "stock_selection_features_v5",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "metadata": {"derived_readout_eligible": False},
            "by_trader": {},
        },
    )

    payload = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=True)
    summary = _require_mapping(payload["summary"])
    slice_rows = _require_mapping_rows(payload["slice_rows"])
    slice_kind_order = _require_string_rows(payload["slice_kind_order"])

    assert payload["status"] == "ok"
    assert summary["history_file_count"] == 4
    assert summary["deduped_snapshot_count"] == 1
    assert summary["included_snapshot_count"] == 1
    env_rows = [row for row in slice_rows if row["slice_kind"] == "market_env_probability_top1"]
    assert any(row["slice_value"] == "trend_up" and row["rank_ic_mean"] == 0.2 for row in env_rows)
    assert all(row["slice_value"] != "trend_down" for row in env_rows)
    direction_rows = [row for row in slice_rows if row["slice_kind"] == "market_env_direction_axis_top1"]
    volatility_rows = [row for row in slice_rows if row["slice_kind"] == "market_env_volatility_axis_top1"]
    combined_rows = [row for row in slice_rows if row["slice_kind"] == "market_env_axis_combined_state"]
    assert any(row["slice_value"] == "trend_up" and row["rank_ic_mean"] == 0.2 for row in direction_rows)
    assert all(row["slice_value"] != "trend_down" for row in direction_rows)
    assert any(row["slice_value"] == "low_volatility" for row in volatility_rows)
    assert any(row["slice_value"] == "trend_up+low_volatility" for row in combined_rows)
    assert "market_env_axis_combined_state" in slice_kind_order
    assert "legacy_market_environment" not in slice_kind_order
    assert all(not str(row.get("slice_kind") or "").startswith("legacy_market_") for row in slice_rows)
    assert str(summary["pandera_readonly_alerts_path"]).replace("\\", "/").endswith("tmp/pandera_readonly_alerts.jsonl")
    assert summary["pandera_validation_strictness"] == "warning-only"
    assert (runtime_dir / "stock_selection_quality_regime_slice_last.json").exists()
    assert list((runtime_dir / "stock_selection_quality_regime_slice_history").glob("*.json"))


def test_generate_stock_selection_quality_regime_slice_handles_missing_history(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    payload = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=True)

    assert payload["status"] == "missing_stock_selection_quality_history"
    assert payload["slice_rows"] == []
    assert (runtime_dir / "stock_selection_quality_regime_slice_last.json").exists()


def test_generate_stock_selection_quality_regime_slice_emits_readonly_pandera_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    csv_path = runtime_dir / "market_env_daily_facts" / "market_env_daily_facts__000001.SH__demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(
        "trade_date,market_env_probability_distribution_json\n"
        '2026-03-14,"{""high_volatility"":0.05,""low_volatility"":0.15,""trend_up"":0.65,""trend_down"":0.05,""neutral"":0.10}"\n',
        encoding="utf-8",
    )
    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {"status": "ready", "files_by_index_symbol": {"000001.SH": {"path": str(csv_path.as_posix())}}},
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__candidate_live_new.json",
        {
            "generated_at": "2026-03-14T12:00:00Z",
            "as_of_date": "2026-03-14",
            "window_end": "2026-03-14",
            "source": "stock_selection_history_live_scores",
            "execution_mode": "live_selector_history_topk_posterior",
            "design_version": "stock_selection_quality_service_v2_same_day_adjusted_ohlc",
            "feature_set_version": "stock_selection_history_live_scores",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "metadata": {
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "derived_readout_eligible": True,
                "score_semantics": "formal_selector_final_score",
            },
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"5d": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "positive_rate": 0.7, "coverage": 1.0, "sample_days": 6}},
                    "decile_spread_by_horizon": {"5d": {"spread": 0.05}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": 0.03, "q10_return": -0.01, "max_loss": -0.04}},
                }
            },
        },
    )

    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_regime_slice_service.validate_dataframe_contract",
        lambda data, data_type, enabled=None: ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：positive_rate",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        ),
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_regime_slice_service.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level(logging.WARNING)
    payload = generate_stock_selection_quality_regime_slice(runtime_dir=runtime_dir, write=False)

    assert payload["status"] == "ok"
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text


def test_generate_stock_selection_quality_regime_slice_can_fail_fast_on_pandera_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    csv_path = runtime_dir / "market_env_daily_facts" / "market_env_daily_facts__000001.SH__demo.csv"
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.write_text(
        "trade_date,market_env_probability_distribution_json\n"
        '2026-03-14,"{""high_volatility"":0.05,""low_volatility"":0.15,""trend_up"":0.65,""trend_down"":0.05,""neutral"":0.10}"\n',
        encoding="utf-8",
    )
    _write_json(
        runtime_dir / "market_env_daily_facts_last.json",
        {"status": "ready", "files_by_index_symbol": {"000001.SH": {"path": str(csv_path.as_posix())}}},
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__candidate_live_new.json",
        {
            "generated_at": "2026-03-14T12:00:00Z",
            "as_of_date": "2026-03-14",
            "window_end": "2026-03-14",
            "source": "stock_selection_history_live_scores",
            "execution_mode": "live_selector_history_topk_posterior",
            "design_version": "stock_selection_quality_service_v2_same_day_adjusted_ohlc",
            "feature_set_version": "stock_selection_history_live_scores",
            "label_family_version": "label_demo",
            "training_profile_id": "profile_demo",
            "metadata": {
                "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
                "derived_readout_eligible": True,
                "score_semantics": "formal_selector_final_score",
            },
            "by_trader": {
                "stable": {
                    "rank_ic_by_horizon": {"5d": {"rank_ic_mean": 0.2, "ic_ir": 2.0, "positive_rate": 0.7, "coverage": 1.0, "sample_days": 6}},
                    "decile_spread_by_horizon": {"5d": {"spread": 0.05}},
                    "topk_quality_by_horizon": {"5d": {"avg_return": 0.03, "q10_return": -0.01, "max_loss": -0.04}},
                }
            },
        },
    )

    calls: list[bool | None] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport:
        calls.append(enabled)
        return ValidationReport(
            total_files=1,
            passed_files=0,
            warning_files=0,
            error_files=1,
            issues=[
                ValidationIssue(
                    severity=ValidationSeverity.ERROR,
                    message="Pandera schema 校验失败：positive_rate",
                    file_path="",
                    details={"data_type": data_type, "enabled": enabled},
                )
            ],
            summary={"validator": "pandera"},
        )

    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_regime_slice_service.validate_dataframe_contract",
        _fake_validate,
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_regime_slice_service.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    with pytest.raises(ValueError, match="fail-fast"):
        generate_stock_selection_quality_regime_slice(
            runtime_dir=runtime_dir,
            write=False,
            pandera_strictness="fail-fast",
        )

    assert calls == [None]
