"""
文件路径：tests/unit/test_structure_intent_phase1a_probe_service.py
文件名：test_structure_intent_phase1a_probe_service.py
文件职责：验证 fix-learn-1 Phase 1a 结构意图只读探针的验收统计口径。
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from zservices.preflight.structure_intent_phase1a_probe_service import (
    DEFAULT_OUTPUT_ROOT,
    _acceptance_read,
    _build_window_report,
    _score_acceptance_read,
    _score_bucket_stats,
    _structure_symbol_readout_map,
    generate_structure_intent_phase1a_probe_report,
)

JsonObject = dict[str, object]


def _require_object(value: object) -> JsonObject:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_text(value: object) -> str:
    assert isinstance(value, str)
    return value


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _write_stock_daily_window(root: Path, *, anchor: date, symbols: list[str]) -> list[str]:
    root.mkdir(parents=True, exist_ok=True)
    days = [anchor - timedelta(days=60 - idx) for idx in range(66)]
    out: list[str] = []
    for day_index, day in enumerate(days):
        ymd = day.strftime("%Y%m%d")
        iso = day.isoformat()
        out.append(ymd)
        lines = ["trade_date,symbol,open,high,low,close,pct_chg,volume"]
        for sym_index, symbol in enumerate(symbols):
            close = 10.0 + day_index * 0.1 + sym_index
            lines.append(f"{iso},{symbol},{close},{close + 0.2},{close - 0.2},{close},1.0,100000")
        (root / f"{ymd}_stock_daily.csv").write_text("\n".join(lines), encoding="utf-8")
    return out


def _window(
    *,
    startup_n: int,
    startup_ret: float,
    pullback_n: int,
    pullback_ret: float,
    distribution_n: int,
    distribution_ret: float,
    breakdown_n: int,
    breakdown_ret: float,
    unknown_n: int,
    unknown_ret: float,
) -> JsonObject:
    def item(n: int, ret: float) -> JsonObject:
        return {
            "row_count": n,
            "forward": {
                "5": {
                    "sample_count": n,
                    "avg_return": ret,
                    "avg_max_drawdown": -0.02,
                    "win_rate": 0.5,
                }
            },
        }

    return {
        "forward_stats_core": {
            "startup_intent": item(startup_n, startup_ret),
            "pullback_wash_intent": item(pullback_n, pullback_ret),
            "distribution_risk": item(distribution_n, distribution_ret),
            "breakdown_or_decay_risk": item(breakdown_n, breakdown_ret),
            "unknown_or_mixed": item(unknown_n, unknown_ret),
        }
    }


def test_structure_intent_stock_daily_symbol_scope_expands_beyond_snapshot_candidates(tmp_path: Path) -> None:
    anchor = date(2026, 1, 22)
    stock_daily_root = tmp_path / "stock_daily"
    daily_days = _write_stock_daily_window(
        stock_daily_root,
        anchor=anchor,
        symbols=["000001.SZ", "000002.SZ"],
    )
    snapshot_path = tmp_path / "2026-01-22_stock_selection_by_trader.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-22",
                "candidate_universe_tradable": ["000001.SZ"],
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["000001.SZ"], "scores": [0.9]},
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    default_window = _build_window_report(
        snapshot_path=snapshot_path,
        stock_daily_root=stock_daily_root,
        stock_behavior_root=tmp_path / "stock_behavior",
        daily_days=daily_days,
        horizons=[5],
        symbol_scope="snapshot_candidates",
    )
    expanded_window = _build_window_report(
        snapshot_path=snapshot_path,
        stock_daily_root=stock_daily_root,
        stock_behavior_root=tmp_path / "stock_behavior",
        daily_days=daily_days,
        horizons=[5],
        symbol_scope="stock_daily_symbols",
    )

    assert default_window["symbol_scope"] == "snapshot_candidates"
    assert default_window["candidate_symbol_count"] == 1
    default_symbol_readout_map = _require_object(default_window["symbol_readout_map"])
    assert set(default_symbol_readout_map) == {"000001.SZ"}
    assert expanded_window["symbol_scope"] == "stock_daily_symbols"
    assert expanded_window["candidate_symbol_count"] == 2
    expanded_symbol_readout_map = _require_object(expanded_window["symbol_readout_map"])
    assert set(expanded_symbol_readout_map) == {"000001.SZ", "000002.SZ"}
    assert _require_object(expanded_symbol_readout_map["000002.SZ"])["sample_scope"] == "candidate_pool_only"


def test_acceptance_unknown_ratio_uses_main_structure_denominator_only() -> None:
    windows: list[JsonObject] = [
        _window(
            startup_n=20,
            startup_ret=0.03,
            pullback_n=20,
            pullback_ret=0.03,
            distribution_n=100,
            distribution_ret=0.01,
            breakdown_n=100,
            breakdown_ret=0.01,
            unknown_n=40,
            unknown_ret=0.02,
        ),
        _window(
            startup_n=20,
            startup_ret=0.03,
            pullback_n=20,
            pullback_ret=0.03,
            distribution_n=100,
            distribution_ret=0.01,
            breakdown_n=100,
            breakdown_ret=0.01,
            unknown_n=40,
            unknown_ret=0.02,
        ),
    ]

    out = _acceptance_read(windows, horizons=[5])

    assert out["unknown_or_mixed_ratio"] == 0.5
    checks = _require_object(out["checks"])
    assert checks["unknown_or_mixed_ratio_le_70pct"] is True
    assert checks["min_two_focus_labels_sample_ge_30"] is True
    assert checks["positive_vs_risk_5d_return_diff_ge_0_5pct_or_drawdown_diff_ge_1pct"] is True


def test_score_acceptance_read_requires_two_scores_with_separation() -> None:
    windows: list[JsonObject] = [
        {
            "score_bucket_stats_core": {
                "startup_strength": {
                    "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.03, "avg_max_drawdown": -0.02}}},
                    "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
                },
                "pullback_quality": {
                    "high": {"forward": {"5": {"sample_count": 25, "avg_return": 0.025, "avg_max_drawdown": -0.02}}},
                    "very_low": {"forward": {"5": {"sample_count": 25, "avg_return": 0.005, "avg_max_drawdown": -0.03}}},
                },
                "distribution_risk_score": {
                    "high": {"forward": {"5": {"sample_count": 28, "avg_return": -0.02, "avg_max_drawdown": -0.04}}},
                    "very_low": {"forward": {"5": {"sample_count": 28, "avg_return": 0.01, "avg_max_drawdown": -0.02}}},
                },
                "breakdown_risk_score": {
                    "high": {"forward": {"5": {"sample_count": 26, "avg_return": -0.01, "avg_max_drawdown": -0.05}}},
                    "very_low": {"forward": {"5": {"sample_count": 26, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
                },
            }
        }
    ]

    out = _score_acceptance_read(windows, horizons=[5])

    checks = _require_object(out["checks"])
    score_rows = _require_object(out["score_rows"])
    pullback_quality = _require_object(score_rows["pullback_quality"])
    assert checks["all_scores_have_some_bucket_coverage"] is True
    assert checks["at_least_two_scores_have_high_vs_very_low_separation"] is True
    assert out["phase1c_allowed"] is True
    assert pullback_quality["path_stat_confidence"] == 0.65
    assert pullback_quality["path_stat_confidence_bucket"] == "medium"


def test_score_acceptance_read_marks_low_confidence_when_samples_and_stability_are_weak() -> None:
    windows: list[JsonObject] = [
        {
            "score_bucket_stats_core": {
                "pullback_quality": {
                    "high": {"forward": {"5": {"sample_count": 6, "avg_return": 0.02, "avg_max_drawdown": -0.02}}},
                    "very_low": {"forward": {"5": {"sample_count": 6, "avg_return": 0.01, "avg_max_drawdown": -0.03}}},
                }
            }
        },
        {
            "score_bucket_stats_core": {
                "pullback_quality": {
                    "high": {"forward": {"5": {"sample_count": 6, "avg_return": 0.00, "avg_max_drawdown": -0.02}}},
                    "very_low": {"forward": {"5": {"sample_count": 6, "avg_return": 0.01, "avg_max_drawdown": -0.03}}},
                }
            }
        },
    ]

    out = _score_acceptance_read(windows, horizons=[5])

    score_rows = _require_object(out["score_rows"])
    pullback_quality = _require_object(score_rows["pullback_quality"])
    assert pullback_quality["forward_path_stability_score"] == 0.5
    assert _require_float(pullback_quality["path_stat_confidence"]) < 0.4
    assert pullback_quality["path_stat_confidence_bucket"] == "low"


def test_score_bucket_stats_uses_adaptive_quantile_bucket_for_phase1b_research() -> None:
    rows: list[JsonObject] = []
    for idx in range(12):
        base = idx / 11
        rows.append(
            {
                "structure_scores": {
                    "startup_strength": base,
                    "pullback_quality": base * 0.8,
                    "distribution_risk_score": base * 0.6,
                    "breakdown_risk_score": base * 0.4,
                },
                "future": {
                    "5": {
                        "status": "ready",
                        "future_return": 0.01 * idx,
                        "future_max_drawdown": -0.01,
                        "future_max_runup": 0.02,
                    }
                },
            }
        )

    out = _score_bucket_stats(rows, horizons=[5])

    startup = _require_object(out["startup_strength"])
    assert startup["bucket_mode"] == "adaptive_quantile_v1"
    assert _require_object(startup["bucket_thresholds"])["q25"] is not None
    assert _require_int(_require_object(startup["high"])["row_count"]) > 0
    assert _require_int(_require_object(startup["very_low"])["row_count"]) > 0


def test_structure_symbol_readout_map_keeps_full_candidate_rows_without_future_payload() -> None:
    rows: list[JsonObject] = [
        {
            "trade_date": "2026-05-12",
            "symbol": "600001.SH",
            "sample_scope": "candidate_pool_only",
            "trader_hits": [],
            "structure_label": "pullback_continuation",
            "risk_flags": [],
            "context_tags": ["trend_resume"],
            "label_confidence": 0.81,
            "score_confidence": 0.76,
            "structure_scores": {"pullback_quality": 0.72},
            "rule_support_count": 3,
            "rule_conflict_count": 0,
            "row_status": "ready",
            "coverage_ratio": 1.0,
            "coverage_ratio_bucket": "complete",
            "missing_required_features": [],
            "freshness_days": 0,
            "future": {"5": {"future_return": 0.01}},
        },
        {
            "trade_date": "2026-05-12",
            "symbol": "300001.SZ",
            "sample_scope": "trader_hit",
            "trader_hits": ["trend"],
            "structure_label": "distribution_risk",
            "risk_flags": ["distribution_risk"],
            "context_tags": ["high_position"],
            "label_confidence": 0.74,
            "score_confidence": 0.71,
            "structure_scores": {"distribution_risk_score": 0.69},
            "rule_support_count": 2,
            "rule_conflict_count": 1,
            "row_status": "ready",
            "coverage_ratio": 1.0,
            "coverage_ratio_bucket": "complete",
            "missing_required_features": [],
            "freshness_days": 0,
        },
    ]

    out = _structure_symbol_readout_map(rows)

    assert set(out) == {"600001.SH", "300001.SZ"}
    first_row = _require_object(out["600001.SH"])
    second_row = _require_object(out["300001.SZ"])
    assert _require_object(first_row["structure_scores"])["pullback_quality"] == 0.72
    assert second_row["trader_hits"] == ["trend"]
    assert "future" not in out["600001.SH"]


def test_generate_structure_intent_phase1c_writes_tmp_report_and_manifest(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    dummy_snapshot = tmp_path / "dummy_snapshot.json"
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._select_snapshot_paths",
        lambda **kwargs: [dummy_snapshot],
    )
    ready_window = {
        "status": "ready",
        "trade_date": "2026-04-17",
        "score_bucket_stats_core": {
            "startup_strength": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.03, "avg_max_drawdown": -0.02}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
            },
            "pullback_quality": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.025, "avg_max_drawdown": -0.02}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.005, "avg_max_drawdown": -0.03}}},
            },
            "distribution_risk_score": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": -0.02, "avg_max_drawdown": -0.04}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.01, "avg_max_drawdown": -0.02}}},
            },
            "breakdown_risk_score": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
            },
        },
        "forward_stats_core": {},
        "sample_rows_preview": [],
    }
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._build_window_report",
        lambda **kwargs: ready_window,
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._available_stock_daily_days",
        lambda root: ["20260417"],
    )

    report = generate_structure_intent_phase1a_probe_report(
        snapshot_root=tmp_path / "snapshots",
        stock_daily_root=tmp_path / "stock_daily",
        stock_behavior_root=tmp_path / "stock_behavior",
        mode="phase1b_scores",
        output_root=tmp_path / "runtime_tmp",
        write=True,
    )

    last_path = tmp_path / "runtime_tmp" / "structure_intent_report_last.json"
    manifest_path = tmp_path / "runtime_tmp" / "structure_intent_manifest_last.json"
    history_dir = tmp_path / "runtime_tmp" / "structure_intent_report_history"
    assert last_path.exists()
    assert manifest_path.exists()
    assert any(history_dir.glob("*.json"))
    manifest = _require_object(json.loads(manifest_path.read_text(encoding="utf-8")))
    assert manifest["research_only"] is True
    assert report["formal_use_allowed"] is False
    feature_contract = _require_object(report["lgbm_selector_feature_contract"])
    assert feature_contract["allowed_features"] == [
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    ]
    assert feature_contract["allowed_consumers"] == [
        "stock_selection_lgbm_ranker_ssot_dataset_service",
    ]
    assert _require_object(manifest["lgbm_selector_feature_contract"]) == feature_contract
    assert _require_text(_require_object(manifest["artifacts"])["report_last"]).endswith(
        "structure_intent_report_last.json"
    )
    assert manifest["coverage_ratio"] == 1.0
    assert manifest["missing_required_features"] == [
        "snapshot_root_missing",
        "stock_daily_root_missing",
        "stock_behavior_root_missing",
    ]
    assert report["coverage_ratio"] == 1.0
    assert report["quality_status"] == "ready"
    assert _require_object(report["write_scope"])["status"] == "tmp_only"


def test_generate_structure_intent_window_uses_stock_behavior_dataframe_as_ready(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    dummy_snapshot = tmp_path / "dummy_snapshot.json"
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._select_snapshot_paths",
        lambda **kwargs: [dummy_snapshot],
    )
    ready_window = {
        "status": "ready",
        "trade_date": "2026-05-12",
        "candidate_symbol_count": 2,
        "trader_hit_symbol_count": 1,
        "rows_built": 2,
        "core_rows_built": 1,
        "coverage_ratio": 1.0,
        "missing_required_features": [],
        "score_bucket_stats_core": {
            "startup_strength": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.03, "avg_max_drawdown": -0.02}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
            },
            "pullback_quality": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.025, "avg_max_drawdown": -0.02}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.005, "avg_max_drawdown": -0.03}}},
            },
            "distribution_risk_score": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": -0.02, "avg_max_drawdown": -0.04}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.01, "avg_max_drawdown": -0.02}}},
            },
            "breakdown_risk_score": {
                "bucket_mode": "adaptive_quantile_v1",
                "bucket_thresholds": {"q25": 0.1, "q50": 0.2, "q75": 0.3},
                "high": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
                "very_low": {"forward": {"5": {"sample_count": 30, "avg_return": 0.00, "avg_max_drawdown": -0.03}}},
            },
        },
        "forward_stats_core": {},
        "sample_rows_preview": [
            {
                "symbol": "000001.SZ",
                "sample_scope": "trader_hit",
                "row_status": "ready",
                "coverage_ratio": 1.0,
                "missing_required_features": [],
            }
        ],
    }
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._build_window_report",
        lambda **kwargs: ready_window,
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._available_stock_daily_days",
        lambda root: ["20260512"],
    )

    report = generate_structure_intent_phase1a_probe_report(
        snapshot_root=tmp_path / "snapshots",
        stock_daily_root=tmp_path / "stock_daily",
        stock_behavior_root=tmp_path / "stock_behavior",
        mode="phase1b_scores",
        output_root=tmp_path / "runtime_tmp",
        write=False,
    )

    assert report["quality_status"] == "ready"
    assert report["missing_required_features"] == []
    assert report["row_degraded_count_preview"] == 0


def test_generate_structure_intent_defaults_to_fullscope_output_and_symbol_scope(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    dummy_snapshot = tmp_path / "dummy_snapshot.json"
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._select_snapshot_paths",
        lambda **kwargs: [dummy_snapshot],
    )
    captured: JsonObject = {}

    def _fake_build_window_report(**kwargs: object) -> JsonObject:
        captured["symbol_scope"] = kwargs.get("symbol_scope")
        return {
            "status": "ready",
            "trade_date": "2026-05-12",
            "candidate_symbol_count": 1,
            "trader_hit_symbol_count": 1,
            "rows_built": 1,
            "core_rows_built": 1,
            "coverage_ratio": 1.0,
            "missing_required_features": [],
            "score_bucket_stats_core": {},
            "forward_stats_core": {},
            "sample_rows_preview": [],
        }

    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._build_window_report",
        _fake_build_window_report,
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._available_stock_daily_days",
        lambda root: ["20260512"],
    )
    monkeypatch.chdir(tmp_path)

    report = generate_structure_intent_phase1a_probe_report(
        snapshot_root=tmp_path / "snapshots",
        stock_daily_root=tmp_path / "stock_daily",
        stock_behavior_root=tmp_path / "stock_behavior",
        mode="phase1b_scores",
        write=True,
    )

    assert captured["symbol_scope"] == "stock_daily_symbols"
    assert _require_object(report["inputs"])["symbol_scope"] == "stock_daily_symbols"
    assert Path(_require_text(_require_object(report["artifacts"])["report_last"])) == (
        DEFAULT_OUTPUT_ROOT / "structure_intent_report_last.json"
    )


def test_generate_structure_intent_write_blocks_legacy_snapshot_candidates(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._select_snapshot_paths",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._available_stock_daily_days",
        lambda root: [],
    )

    with pytest.raises(ValueError, match="legacy_structure_intent_write_retired"):
        generate_structure_intent_phase1a_probe_report(
            snapshot_root=tmp_path / "snapshots",
            stock_daily_root=tmp_path / "stock_daily",
            stock_behavior_root=tmp_path / "stock_behavior",
            mode="phase1b_scores",
            symbol_scope="snapshot_candidates",
            output_root=tmp_path / "runtime_tmp",
            write=True,
        )


def test_generate_structure_intent_write_blocks_legacy_runtime_tmp_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._select_snapshot_paths",
        lambda **kwargs: [],
    )
    monkeypatch.setattr(
        "zservices.preflight.structure_intent_phase1a_probe_service._available_stock_daily_days",
        lambda root: [],
    )

    with pytest.raises(ValueError, match="legacy_structure_intent_output_root_retired"):
        generate_structure_intent_phase1a_probe_report(
            snapshot_root=tmp_path / "snapshots",
            stock_daily_root=tmp_path / "stock_daily",
            stock_behavior_root=tmp_path / "stock_behavior",
            mode="phase1b_scores",
            symbol_scope="stock_daily_symbols",
            output_root="runtime_data/tmp",
            write=True,
        )
