"""
文件路径：tests/unit/zservices/training/test_stock_selection_quality_weekly_rollup_service.py
文件名：test_stock_selection_quality_weekly_rollup_service.py
文件职责：验证 ICIR 周度汇总服务的最小契约，避免真实周度与回放周度被混成一条线。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pandas as pd
import pytest

from share.types import ValidationIssue, ValidationReport, ValidationSeverity
from zservices.training.stock_selection_quality_weekly_rollup_service import (
    generate_stock_selection_quality_weekly_rollup,
)


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _snapshot(
    *,
    as_of_date: str,
    source: str,
    execution_mode: str,
    rank_ic: float,
    trader: str = "stable",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "as_of_date": as_of_date,
        "source": source,
        "execution_mode": execution_mode,
        "by_trader": {
            trader: {
                "rank_ic_by_horizon": {
                    "5d": {"rank_ic_mean": rank_ic, "ic_ir": rank_ic * 10.0, "positive_rate": 1.0, "coverage": 1.0, "sample_days": 2},
                    "60d": {"rank_ic_mean": rank_ic / 2.0, "ic_ir": rank_ic * 5.0, "positive_rate": 0.5, "coverage": 0.5, "sample_days": 1},
                },
                "decile_spread_by_horizon": {
                    "5d": {"spread": rank_ic / 3.0},
                    "60d": {"spread": rank_ic / 4.0},
                },
                "topk_quality_by_horizon": {
                    "5d": {"avg_return": rank_ic / 5.0, "q10_return": -0.01, "max_loss": -0.03},
                    "60d": {"avg_return": rank_ic / 6.0, "q10_return": -0.02, "max_loss": -0.06},
                },
            }
        },
    }
    if source == "stock_selection_history_live_scores":
        payload["design_version"] = "stock_selection_quality_service_v2_same_day_adjusted_ohlc"
        payload["metadata"] = {
            "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
            "derived_readout_eligible": True,
            "all_requested_traders_mature": True,
            "score_semantics": "formal_selector_final_score",
        }
    return payload


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_mapping_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_mapping(item) for item in value]


def test_generate_stock_selection_quality_weekly_rollup_writes_real_and_replay_views(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    _write_json(
        history_dir / "2026-03-07_stock_selection_quality__candidate_live_a.json",
        _snapshot(as_of_date="2026-03-07", source="stock_selection_history_live_scores", execution_mode="live_selector_history_topk_posterior", rank_ic=0.3),
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__candidate_live_b.json",
        _snapshot(as_of_date="2026-03-14", source="stock_selection_history_live_scores", execution_mode="live_selector_history_topk_posterior", rank_ic=0.4),
    )
    _write_json(
        history_dir / "2026-03-14_stock_selection_quality__training_replay_b.json",
        _snapshot(as_of_date="2026-03-14", source="training_manifest_full_features", execution_mode="training_manifest_replay", rank_ic=0.2),
    )
    _write_json(
        history_dir / "2026-03-21_stock_selection_quality__training_runtime_c.json",
        _snapshot(as_of_date="2026-03-21", source="ssot_cross_section_ranker_groups", execution_mode="training_runtime", rank_ic=0.5),
    )
    legacy_real = _snapshot(
        as_of_date="2026-03-01",
        source="stock_selection_history_live_scores",
        execution_mode="live_selector_history_topk_posterior",
        rank_ic=9.9,
    )
    legacy_real.pop("design_version", None)
    legacy_real.pop("metadata", None)
    _write_json(history_dir / "2026-03-01_stock_selection_quality__legacy_raw_real.json", legacy_real)
    diagnostic = _snapshot(
        as_of_date="2026-03-21",
        source="training_manifest_full_features",
        execution_mode="training_manifest_replay",
        rank_ic=-0.9,
    )
    diagnostic["metadata"] = {"derived_readout_eligible": False}
    _write_json(history_dir / "2026-03-21_stock_selection_quality__diagnostic.json", diagnostic)

    payload = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=True)
    summary = _require_mapping(payload["summary"])
    lane_snapshot_counts = _require_mapping(summary["lane_snapshot_counts"])
    weekly_rows = _require_mapping_rows(payload["weekly_rows"])
    window_summaries = _require_mapping_rows(payload["window_summaries"])

    assert payload["status"] == "ok"
    assert summary["included_snapshot_count"] == 2
    assert summary["skipped_file_count"] == 4
    assert lane_snapshot_counts["real_weekly"] == 2
    assert lane_snapshot_counts.get("replay_weekly", 0) == 0
    assert any(row["lane"] == "real_weekly" for row in weekly_rows)
    assert all(row["lane"] != "replay_weekly" for row in weekly_rows)
    assert any(item["lane"] == "real_weekly" and item["weeks_requested"] == 4 for item in window_summaries)
    assert next(item for item in window_summaries if item["lane"] == "real_weekly")["latest_as_of_date"] == "2026-03-14"
    assert all(item["lane"] != "replay_weekly" for item in window_summaries)
    assert str(summary["pandera_readonly_alerts_path"]).replace("\\", "/").endswith("tmp/pandera_readonly_alerts.jsonl")
    assert summary["pandera_validation_strictness"] == "warning-only"
    assert (runtime_dir / "stock_selection_quality_weekly_rollup_last.json").exists()
    assert list((runtime_dir / "stock_selection_quality_weekly_rollup_history").glob("*.json"))


def test_generate_stock_selection_quality_weekly_rollup_handles_missing_history(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"

    payload = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=True)

    assert payload["status"] == "missing_stock_selection_quality_history"
    assert payload["weekly_rows"] == []
    assert payload["window_summaries"] == []
    assert (runtime_dir / "stock_selection_quality_weekly_rollup_last.json").exists()


def test_generate_stock_selection_quality_weekly_rollup_emits_readonly_pandera_warning(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    _write_json(
        history_dir / "2026-03-07_stock_selection_quality__candidate_live_a.json",
        _snapshot(as_of_date="2026-03-07", source="stock_selection_history_live_scores", execution_mode="live_selector_history_topk_posterior", rank_ic=0.3),
    )

    call_contracts: list[str] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        call_contracts.append(str(data_type))
        if str(data_type) == "stock_selection_quality_weekly_rollup_rows":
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
        return None

    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.validate_dataframe_contract",
        _fake_validate,
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    caplog.set_level(logging.WARNING)
    payload = generate_stock_selection_quality_weekly_rollup(runtime_dir=runtime_dir, write=False)

    assert payload["status"] == "ok"
    assert "只读告警" in caplog.text
    assert "runtime_data/tmp/pandera_readonly_alerts.jsonl" in caplog.text
    assert call_contracts == [
        "stock_selection_quality_weekly_rollup_rows",
        "stock_selection_quality_weekly_rollup_window_summaries",
    ]


def test_generate_stock_selection_quality_weekly_rollup_can_disable_pandera_validation_per_call(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    _write_json(
        history_dir / "2026-03-07_stock_selection_quality__candidate_live_a.json",
        _snapshot(as_of_date="2026-03-07", source="stock_selection_history_live_scores", execution_mode="live_selector_history_topk_posterior", rank_ic=0.3),
    )

    calls: list[tuple[str, bool | None]] = []

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        calls.append((str(data_type), enabled))
        return None

    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.validate_dataframe_contract",
        _fake_validate,
    )

    payload = generate_stock_selection_quality_weekly_rollup(
        runtime_dir=runtime_dir,
        write=False,
        pandera_enabled=False,
    )

    assert payload["status"] == "ok"
    assert calls == [
        ("stock_selection_quality_weekly_rollup_rows", False),
        ("stock_selection_quality_weekly_rollup_window_summaries", False),
    ]


def test_generate_stock_selection_quality_weekly_rollup_can_fail_fast_on_pandera_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    history_dir = runtime_dir / "stock_selection_quality_history"
    _write_json(
        history_dir / "2026-03-07_stock_selection_quality__candidate_live_a.json",
        _snapshot(as_of_date="2026-03-07", source="stock_selection_history_live_scores", execution_mode="live_selector_history_topk_posterior", rank_ic=0.3),
    )

    def _fake_validate(data: pd.DataFrame, data_type: str, enabled: bool | None = None) -> ValidationReport | None:
        if str(data_type) == "stock_selection_quality_weekly_rollup_rows":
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
        return None

    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.validate_dataframe_contract",
        _fake_validate,
    )
    monkeypatch.setattr(
        "zservices.training.stock_selection_quality_weekly_rollup_service.append_pandera_readonly_alert",
        lambda **kwargs: "runtime_data/tmp/pandera_readonly_alerts.jsonl",
    )

    with pytest.raises(ValueError, match="fail-fast"):
        generate_stock_selection_quality_weekly_rollup(
            runtime_dir=runtime_dir,
            write=False,
            pandera_strictness="fail-fast",
        )
