"""
文件路径：tests/unit/zservices/training/test_stock_selection_quality_service.py
文件名：test_stock_selection_quality_service.py
文件职责：验证 stock_selection_quality_service 的快照计算、落盘与摘要读取。
"""

from __future__ import annotations

import json
import pickle
from pathlib import Path

import numpy as np
import pytest

from share.contracts.stock_selection_quality_contracts import StockSelectionQualitySnapshot, TraderQualitySnapshot
from zservices.training import stock_selection_quality_service as quality_service
from zservices.training.stock_selection_quality_service import (
    build_stock_selection_quality_snapshot_from_candidate_history,
    build_stock_selection_quality_snapshot_from_frozen_selector_snapshots,
    build_stock_selection_quality_snapshot_from_live_selector_history,
    build_stock_selection_quality_snapshot_from_ranker_parts,
    build_stock_selection_quality_snapshot_from_training_manifest,
    load_latest_trader_quality_manifest_summary,
    persist_stock_selection_quality_snapshot,
)


def _write_adj_factor_days(
    *,
    unified_root: Path,
    trading_days: list[str],
    factor_by_day_and_symbol: dict[str, dict[str, float]] | None = None,
) -> None:
    adj_factor_dir = unified_root / "raw" / "stock" / "adj_factor" / "daily"
    adj_factor_dir.mkdir(parents=True, exist_ok=True)
    overrides = factor_by_day_and_symbol or {}
    for ymd in trading_days:
        factors = {"S1": 1.0, "S2": 1.0, **overrides.get(ymd, {})}
        (adj_factor_dir / f"{ymd}_adj_factor.csv").write_text(
            "symbol,adj_factor\n" + "".join(f"{symbol},{factor}\n" for symbol, factor in factors.items()),
            encoding="utf-8",
        )


def _build_group(multiplier: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    scores = np.arange(10, dtype=float)
    future_returns = scores * float(multiplier)
    X_group = np.column_stack(
        [
            np.arange(10, dtype=float),
            np.arange(10, dtype=float) * 2.0,
            np.arange(10, dtype=float) * 0.5,
            np.arange(10, dtype=float) * 0.25,
        ]
    )
    return scores, future_returns, X_group


class _FakePredictModel:
    def predict(self, X):
        arr = np.asarray(X, dtype=float)
        if arr.ndim != 2 or arr.shape[0] <= 0:
            return np.asarray([], dtype=float)
        return arr[:, 0] * 2.0 + arr[:, 1] * 0.1


@pytest.mark.parametrize("second_group_date, expected_ic_coverage", [("2026-04-04", 1.0), ("2026-03-28", 2.0)])
def test_build_stock_selection_quality_snapshot_and_persist(tmp_path, second_group_date, expected_ic_coverage) -> None:
    score_a, ret5_a, x_a = _build_group(0.01)
    score_b, ret5_b, x_b = _build_group(0.02)
    dd_a = np.linspace(0.01, 0.10, 10, dtype=float)
    dd_b = np.linspace(0.02, 0.11, 10, dtype=float)

    snapshot = build_stock_selection_quality_snapshot_from_ranker_parts(
        quality_run_id="quality_job_1",
        as_of_date="2026-04-05",
        trader_payloads={
            "stable": {
                "feature_cols": ["return_5d", "return_10d", "pe_ttm", "pb"],
                "parts_X": {"val": [x_a, x_b]},
                "group_symbols": {
                    "val": [
                        [f"A{idx:02d}" for idx in range(10)],
                        [f"B{idx:02d}" for idx in range(10)],
                    ]
                },
                "group_sizes": {"val": [10, 10]},
                "group_as_of_dates": {"val": ["2026-03-28", second_group_date]},
                "future_return_parts": {
                    "val": {
                        "5d": [ret5_a, ret5_b],
                        "10d": [ret5_a * 1.1, ret5_b * 1.1],
                        "20d": [ret5_a * 1.2, ret5_b * 1.2],
                        "60d": [ret5_a * 1.5, ret5_b * 1.5],
                    }
                },
                "future_max_drawdown_parts": {
                    "val": {
                        "5d": [dd_a, dd_b],
                        "10d": [dd_a * 1.1, dd_b * 1.1],
                        "20d": [dd_a * 1.2, dd_b * 1.2],
                        "60d": [dd_a * 1.5, dd_b * 1.5],
                    }
                },
                "score_parts": {"val": [score_a, score_b]},
            }
        },
        feature_set_version="stock_selection_features_v5",
        label_family_version="label_v7",
        training_profile_id="stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        execution_mode="training_runtime",
        include_splits=("val",),
    )

    payload = snapshot.to_dict()
    stable = payload["by_trader"]["stable"]
    assert payload["window_start"] == "2026-03-28"
    assert payload["window_end"] == second_group_date
    assert stable["candidate_pool_stats"]["coverage_days"] == 2
    assert payload["canonical_horizons_days"] == [5, 10, 20, 60]
    assert stable["rank_ic_by_horizon"]["5d"]["sample_days"] == 2
    assert stable["rank_ic_by_horizon"]["5d"]["coverage"] == expected_ic_coverage
    assert stable["rank_ic_by_horizon"]["5d"]["rank_ic_mean"] > 0.99
    assert stable["rank_ic_by_horizon"]["60d"]["sample_days"] == 2
    assert stable["rank_ic_by_horizon"]["60d"]["rank_ic_mean"] > 0.99
    assert stable["decile_spread_by_horizon"]["5d"]["spread"] > 0.0
    assert stable["decile_spread_by_horizon"]["5d"]["candidate_pool_avg_return"] > 0.0
    assert stable["decile_spread_by_horizon"]["5d"]["top_decile_positive_rate"] == 1.0
    assert stable["decile_spread_by_horizon"]["5d"]["top_decile_turnover_rate"] == 1.0
    assert stable["decile_spread_by_horizon"]["60d"]["spread"] > 0.0
    assert stable["topk_quality_by_horizon"]["5d"]["avg_return"] > 0.0
    assert stable["topk_quality_by_horizon"]["60d"]["avg_return"] > 0.0
    assert stable["topk_quality_by_horizon"]["5d"]["avg_max_drawdown"] > 0.0
    assert stable["topk_quality_by_horizon"]["5d"]["excess_vs_candidate_pool"] == 0.0
    assert stable["topk_quality_by_horizon"]["5d"]["turnover_rate"] == 1.0
    assert np.isclose(stable["topk_quality_by_horizon"]["5d"]["worst_max_drawdown"], 0.11)
    assert stable["topk_quality_by_horizon"]["60d"]["avg_max_drawdown"] > stable["topk_quality_by_horizon"]["5d"]["avg_max_drawdown"]
    assert stable["feature_group_ic_by_horizon"]["5d"]["ungrouped"]["feature_count"] == 4
    assert stable["feature_group_ic_by_horizon"]["60d"]["ungrouped"]["feature_count"] == 4

    snapshot.by_trader.update(
        {
            trader: TraderQualitySnapshot(trader_type=trader)
            for trader in ("trend", "opportunistic", "explorer")
        }
    )
    paths = persist_stock_selection_quality_snapshot(runtime_dir=tmp_path, snapshot=snapshot)
    assert paths["last_path"].endswith("stock_selection_quality_last.json")
    assert paths["history_path"].endswith("quality_job_1.json")

    last_payload = json.loads((tmp_path / "stock_selection_quality_last.json").read_text(encoding="utf-8"))
    assert last_payload["quality_run_id"] == "quality_job_1"

    summary = load_latest_trader_quality_manifest_summary(
        runtime_dir=tmp_path,
        trader_type="stable",
        as_of_date="2026-04-05",
    )
    assert summary["status"] == "ready"
    rank_ic_by_horizon = summary["rank_ic_by_horizon"]
    assert isinstance(rank_ic_by_horizon, dict)
    rank_ic_5d = rank_ic_by_horizon["5d"]
    assert isinstance(rank_ic_5d, dict)
    rank_ic_mean = rank_ic_5d["rank_ic_mean"]
    assert isinstance(rank_ic_mean, (int, float))
    assert rank_ic_mean > 0.99


def test_load_latest_trader_quality_manifest_summary_marks_stale(tmp_path) -> None:
    score_a, ret5_a, x_a = _build_group(0.01)
    snapshot = build_stock_selection_quality_snapshot_from_ranker_parts(
        quality_run_id="quality_job_stale",
        as_of_date="2026-04-04",
        trader_payloads={
            "stable": {
                "feature_cols": ["return_5d", "pe_ttm"],
                "parts_X": {"val": [x_a[:, :2]]},
                "group_sizes": {"val": [10]},
                "group_as_of_dates": {"val": ["2026-04-04"]},
                "future_return_parts": {"val": {"5d": [ret5_a], "10d": [ret5_a], "20d": [ret5_a], "60d": [ret5_a]}},
                "score_parts": {"val": [score_a]},
            }
        },
        feature_set_version="stock_selection_features_v5",
        label_family_version="label_v7",
        training_profile_id="profile_demo",
    )
    snapshot.by_trader.update(
        {
            trader: TraderQualitySnapshot(trader_type=trader)
            for trader in ("trend", "opportunistic", "explorer")
        }
    )
    persist_stock_selection_quality_snapshot(runtime_dir=tmp_path, snapshot=snapshot)

    summary = load_latest_trader_quality_manifest_summary(
        runtime_dir=tmp_path,
        trader_type="stable",
        as_of_date="2026-04-05",
    )
    assert summary["status"] == "stale"
    assert summary["expected_as_of_date"] == "2026-04-05"


def test_load_latest_trader_quality_manifest_summary_rejects_ineligible_shared_latest(tmp_path: Path) -> None:
    payload = {
        "quality_run_id": "partial_live_snapshot",
        "as_of_date": "2026-04-05",
        "metadata": {
            "derived_readout_eligible": False,
            "rank_ic_unavailable_reason": "partial_trader_coverage",
        },
        "by_trader": {
            "stable": {"trader_type": "stable"},
        },
    }
    path = tmp_path / "stock_selection_quality_last.json"
    path.write_text(json.dumps(payload), encoding="utf-8")

    summary = load_latest_trader_quality_manifest_summary(
        runtime_dir=tmp_path,
        trader_type="stable",
        as_of_date="2026-04-05",
    )

    assert summary["status"] == "ineligible"
    assert summary["reason"] == "shared_latest_requires_all_four_traders"


def test_persist_cannot_upgrade_producer_ineligible_snapshot(tmp_path: Path) -> None:
    snapshot = StockSelectionQualitySnapshot(
        quality_run_id="producer_ineligible",
        generated_at="2026-04-05T00:00:00Z",
        as_of_date="2026-04-04",
        window_start="2026-04-01",
        window_end="2026-04-04",
        design_version="stock_selection_quality_service_v2_same_day_adjusted_ohlc",
        feature_set_version="demo",
        label_family_version="demo",
        training_profile_id="demo",
        metadata={"derived_readout_eligible": False},
    )

    paths = persist_stock_selection_quality_snapshot(
        runtime_dir=tmp_path,
        snapshot=snapshot,
        update_last=True,
        derived_readout_eligible=True,
    )

    assert paths["last_path"] == ""
    persisted = json.loads(Path(paths["history_path"]).read_text(encoding="utf-8"))
    assert persisted["metadata"]["derived_readout_eligible"] is False


def test_persist_partial_snapshot_keeps_shared_latest_and_writes_history(tmp_path: Path) -> None:
    complete = StockSelectionQualitySnapshot(
        quality_run_id="complete",
        generated_at="2026-04-05T00:00:00Z",
        as_of_date="2026-04-04",
        window_start="2026-04-01",
        window_end="2026-04-04",
        design_version="demo",
        feature_set_version="demo",
        label_family_version="demo",
        training_profile_id="demo",
        by_trader={trader: TraderQualitySnapshot(trader_type=trader) for trader in ("stable", "trend", "opportunistic", "explorer")},
    )
    initial_paths = persist_stock_selection_quality_snapshot(runtime_dir=tmp_path, snapshot=complete)
    initial_latest = Path(initial_paths["last_path"]).read_text(encoding="utf-8")

    partial = StockSelectionQualitySnapshot(
        quality_run_id="partial",
        generated_at="2026-04-06T00:00:00Z",
        as_of_date="2026-04-05",
        window_start="2026-04-01",
        window_end="2026-04-05",
        design_version="demo",
        feature_set_version="demo",
        label_family_version="demo",
        training_profile_id="demo",
        by_trader={"stable": TraderQualitySnapshot(trader_type="stable")},
    )
    paths = persist_stock_selection_quality_snapshot(runtime_dir=tmp_path, snapshot=partial, update_last=True)

    assert paths["last_path"] == ""
    assert Path(paths["history_path"]).exists()
    assert Path(initial_paths["last_path"]).read_text(encoding="utf-8") == initial_latest
    history_payload = json.loads(Path(paths["history_path"]).read_text(encoding="utf-8"))
    assert history_payload["quality_run_id"] == "partial"
    assert history_payload["metadata"]["derived_readout_eligible"] is False


def test_build_stock_selection_quality_snapshot_from_candidate_history(tmp_path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    candidate_history_dir = runtime_dir / "candidate_history"
    candidate_history_dir.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)

    trading_days = [
        "20260102",
        "20260105",
        "20260106",
        "20260107",
        "20260108",
        "20260109",
        "20260112",
        "20260113",
        "20260114",
        "20260115",
        "20260116",
        "20260119",
        "20260120",
        "20260121",
        "20260122",
        "20260123",
        "20260126",
        "20260127",
        "20260128",
        "20260129",
        "20260130",
        "20260202",
        "20260203",
        "20260204",
        "20260205",
        "20260206",
    ]
    for idx, ymd in enumerate(trading_days, start=1):
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,open\n"
            f"S1,{100 + idx}\n"
            f"S2,{100 - idx}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=tmp_path / "trad_data" / "unified", trading_days=trading_days)

    for iso_date in ("2026-01-02", "2026-01-05", "2026-01-06"):
        payload = {
            "stock_selector_version_id": "lgbm_ranker__demo",
            "candidate_generation_version_id": "cg_demo",
            "candidate_scores_by_trader": {
                "stable": [
                    {"symbol": "S1", "score": 10.0},
                    {"symbol": "S2", "score": 1.0},
                ]
            },
        }
        (candidate_history_dir / f"{iso_date}_candidate_symbols_by_trader.json").write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )

    snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=tmp_path / "trad_data" / "unified",
        selector_version_id="lgbm_ranker__demo",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=2,
        topk=1,
    )
    stable = snapshot.to_dict()["by_trader"]["stable"]

    assert snapshot.source == "candidate_generation_policy_score_quality"
    assert snapshot.metadata["score_semantics"] == "candidate_generation_policy_score_v1"
    assert snapshot.metadata["selector_quality_use_allowed"] is False
    assert snapshot.metadata["derived_readout_eligible"] is False
    assert stable["candidate_pool_stats"]["coverage_days"] == 2
    assert stable["rank_ic_by_horizon"]["5d"]["sample_days"] == 2
    assert stable["rank_ic_by_horizon"]["5d"]["rank_ic_mean"] > 0.99
    assert stable["rank_ic_by_horizon"]["60d"]["sample_days"] == 0
    assert stable["feature_group_ic_by_horizon"]["5d"] == {}
    assert snapshot.metadata["feature_group_ic_unavailable_reason"] == "candidate_history_has_scores_but_not_full_feature_matrix"
    assert snapshot.metadata["lineage_status"] == "candidate_generation_only"
    assert snapshot.metadata["recent_mature_window_by_trader"]["stable"]["mature_signal_days"] == 2
    assert snapshot.design_version == "stock_selection_quality_service_v2_same_day_adjusted_ohlc"
    assert snapshot.metadata["price_adjustment_semantics"] == "raw_ohlc_times_same_day_adj_factor_v1"
    assert snapshot.metadata["price_adjustment_coverage"]["missing_factor_day_count"] == 0
    assert snapshot.metadata["derived_readout_eligible"] is False


def test_candidate_history_quality_uses_adjusted_returns_across_corporate_action(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    candidate_history_dir = runtime_dir / "candidate_history"
    candidate_history_dir.mkdir(parents=True, exist_ok=True)
    unified_root = tmp_path / "trad_data" / "unified"
    raw_daily_dir = unified_root / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = ["20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112"]
    for ymd in trading_days:
        s1_open = 50.0 if ymd == "20260112" else 100.0
        s2_open = 99.0 if ymd == "20260112" else 100.0
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            f"symbol,open\nS1,{s1_open}\nS2,{s2_open}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(
        unified_root=unified_root,
        trading_days=trading_days,
        factor_by_day_and_symbol={"20260112": {"S1": 2.0}},
    )
    (candidate_history_dir / "2026-01-02_candidate_symbols_by_trader.json").write_text(
        json.dumps(
            {
                "stock_selector_version_id": "lgbm_ranker__adjusted_demo",
                "candidate_scores_by_trader": {
                    "stable": [{"symbol": "S1", "score": 2.0}, {"symbol": "S2", "score": 1.0}]
                },
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=unified_root,
        selector_version_id="lgbm_ranker__adjusted_demo",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=1,
        topk=1,
    )

    stable = snapshot.to_dict()["by_trader"]["stable"]
    assert stable["topk_quality_by_horizon"]["5d"]["avg_return"] == pytest.approx(-0.00064)
    assert stable["rank_ic_by_horizon"]["5d"]["rank_ic_mean"] > 0.99
    assert snapshot.metadata["price_adjustment_coverage"]["missing_factor_bar_count"] == 0

    (unified_root / "raw" / "stock" / "adj_factor" / "daily" / "20260112_adj_factor.csv").write_text(
        "symbol,adj_factor\nS2,1.0\n",
        encoding="utf-8",
    )
    missing_factor_snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=unified_root,
        selector_version_id="lgbm_ranker__adjusted_demo",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=1,
        topk=1,
    )
    missing_factor_stable = missing_factor_snapshot.to_dict()["by_trader"]["stable"]
    assert missing_factor_snapshot.metadata["price_adjustment_coverage"]["missing_factor_bar_count"] == 1
    assert missing_factor_snapshot.metadata["derived_readout_eligible"] is False
    assert missing_factor_stable["topk_quality_by_horizon"]["5d"]["avg_return"] == pytest.approx(-0.01064)

    (unified_root / "raw" / "stock" / "adj_factor" / "daily" / "20260112_adj_factor.csv").unlink()
    missing_day_snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=unified_root,
        selector_version_id="lgbm_ranker__adjusted_demo",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=1,
        topk=1,
    )
    assert missing_day_snapshot.metadata["price_adjustment_coverage"]["missing_factor_day_count"] == 1
    assert missing_day_snapshot.metadata["derived_readout_eligible"] is False


def test_candidate_history_quality_rejects_all_zero_unmatured_readout(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    candidate_history_dir = runtime_dir / "candidate_history"
    candidate_history_dir.mkdir(parents=True, exist_ok=True)
    unified_root = tmp_path / "trad_data" / "unified"
    raw_daily_dir = unified_root / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = ["20260102", "20260105", "20260106", "20260107", "20260108", "20260109"]
    for ymd in trading_days:
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,open\nS1,100\nS2,99\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=unified_root, trading_days=trading_days)
    (candidate_history_dir / "2026-01-02_candidate_symbols_by_trader.json").write_text(
        json.dumps(
            {
                "stock_selector_version_id": "lgbm_ranker__unmatured_demo",
                "candidate_scores_by_trader": {
                    "stable": [{"symbol": "S1", "score": 2.0}, {"symbol": "S2", "score": 1.0}]
                },
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=unified_root,
        selector_version_id="lgbm_ranker__unmatured_demo",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=0,
        topk=1,
    )

    assert snapshot.metadata["mature_posterior_evidence_by_trader"] == {"stable": False}
    assert snapshot.metadata["derived_readout_eligible"] is False


def test_candidate_history_quality_uses_same_day_selection_history_for_missing_lineage(tmp_path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    candidate_history_dir = runtime_dir / "candidate_history"
    selection_history_dir = runtime_dir / "stock_selection_history"
    candidate_history_dir.mkdir(parents=True, exist_ok=True)
    selection_history_dir.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)

    trading_days = [
        "20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112",
    ]
    for idx, ymd in enumerate(trading_days, start=1):
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            f"symbol,open\nS1,{100 + idx}\nS2,{100 - idx}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=tmp_path / "trad_data" / "unified", trading_days=trading_days)
    for iso_date in ("2026-01-02", "2026-01-05"):
        (candidate_history_dir / f"{iso_date}_candidate_symbols_by_trader.json").write_text(
            json.dumps({"candidate_scores_by_trader": {"stable": [{"symbol": "S1", "score": 2.0}, {"symbol": "S2", "score": 1.0}]} }),
            encoding="utf-8",
        )
        (selection_history_dir / f"{iso_date}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": iso_date,
                    "stock_selector_version_id": "lgbm_ranker__same_day",
                    "stock_selector_manifest_path": "runtime_data/manifest.json",
                    "feature_set_version": "feature_set_demo",
                }
            ),
            encoding="utf-8",
        )

    snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=tmp_path / "trad_data" / "unified",
        selector_version_id="lgbm_ranker__same_day",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=2,
        topk=1,
    )

    assert snapshot.metadata["lineage_status"] == "candidate_generation_only"
    assert snapshot.metadata["lineage_missing_file_count"] == 0
    assert snapshot.metadata["lineage_selection_history_fill_file_count"] == 2
    assert snapshot.metadata["lineage_conflict_file_count"] == 0


def test_candidate_history_quality_selector_scope_ignores_unrelated_missing_lineage(tmp_path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    candidate_history_dir = runtime_dir / "candidate_history"
    candidate_history_dir.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = [
        "20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112",
    ]
    for idx, ymd in enumerate(trading_days, start=1):
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            f"symbol,open\nS1,{100 + idx}\nS2,{100 - idx}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=tmp_path / "trad_data" / "unified", trading_days=trading_days)
    payloads = {
        "2026-01-02": {"stock_selector_version_id": "lgbm_ranker__target"},
        "2026-01-05": {"stock_selector_version_id": "lgbm_ranker__target"},
        "2026-01-06": {},
    }
    for iso_date, lineage in payloads.items():
        payload = {
            **lineage,
            "candidate_scores_by_trader": {
                "stable": [{"symbol": "S1", "score": 2.0}, {"symbol": "S2", "score": 1.0}]
            },
        }
        (candidate_history_dir / f"{iso_date}_candidate_symbols_by_trader.json").write_text(
            json.dumps(payload),
            encoding="utf-8",
        )

    snapshot = build_stock_selection_quality_snapshot_from_candidate_history(
        runtime_dir=runtime_dir,
        unified_root=tmp_path / "trad_data" / "unified",
        selector_version_id="lgbm_ranker__target",
        mature_horizon_days_by_trader={"stable": 5},
        recent_mature_signal_days=2,
        topk=1,
    )

    assert snapshot.metadata["lineage_status"] == "candidate_generation_only"
    assert snapshot.metadata["lineage_missing_file_count"] == 0
    assert snapshot.metadata["lineage_rejected_file_count"] == 1


def test_frozen_selector_snapshot_quality_is_topk_only_and_keeps_lineage(tmp_path) -> None:
    root = tmp_path / "frozen_selector"
    root.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = [
        "20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112", "20260113",
        "20260114", "20260115", "20260116", "20260119",
    ]
    for index, ymd in enumerate(trading_days, start=1):
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,open,high,low\n"
            f"S1,{100 + index},{101 + index},{99 + index}\n"
            f"S2,{100 - index},{101 - index},{99 - index}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=tmp_path / "trad_data" / "unified", trading_days=trading_days)
    for iso_date in ("2026-01-02", "2026-01-05", "2026-01-06"):
        (root / f"{iso_date}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": iso_date,
                    "stock_selector_version_id": "lgbm_ranker__frozen_demo",
                    "stock_selection_by_trader": {
                        "stable": {
                            "selected_symbols": ["S1", "S2"],
                            "scores": [2.0, 1.0],
                            "diagnostics": {
                                "feature_set_version": "feature_set_demo",
                                "training_profile_id": "profile_demo",
                                "label_version": "label_demo_stable_h5",
                            },
                        },
                        "trend": {
                            "selected_symbols": ["S1"],
                            "scores": [1.0],
                            "diagnostics": {
                                "feature_set_version": "feature_set_demo",
                                "training_profile_id": "profile_demo",
                                "label_version": "label_demo_trend_h5",
                            },
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

    snapshot = build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
        snapshot_root=root,
        unified_root=tmp_path / "trad_data" / "unified",
        selector_version_id="lgbm_ranker__frozen_demo",
        mature_horizon_days_by_trader={"stable": 5, "trend": 5},
        expected_label_versions_by_trader={"stable": "label_demo_stable_h5", "trend": "label_demo_trend_h5"},
        trader_types=["stable"],
        recent_mature_signal_days=2,
        topk=1,
    )

    payload = snapshot.to_dict()
    stable = payload["by_trader"]["stable"]
    assert snapshot.source == "frozen_selector_snapshot_topk_posterior"
    assert stable["rank_ic_by_horizon"] == {}
    assert stable["decile_spread_by_horizon"] == {}
    assert stable["topk_quality_by_horizon"]["5d"]["avg_return"] > 0.0
    assert stable["topk_quality_by_horizon"]["5d"]["avg_max_drawdown"] > 0.0
    assert "trend" not in payload["by_trader"]
    assert payload["metadata"]["stock_selector_version_id"] == "lgbm_ranker__frozen_demo"
    assert payload["metadata"]["frozen_snapshot_file_count"] == 3
    assert payload["metadata"]["recent_mature_window_by_trader"]["stable"]["mature_signal_days"] == 2
    assert stable["diagnostics"]["label_maturity_horizon_days"] == 5
    assert payload["metadata"]["price_adjustment_semantics"] == "raw_ohlc_times_same_day_adj_factor_v1"

    live_root = tmp_path / "runtime_data" / "stock_selection_history"
    live_root.mkdir(parents=True)
    for source_path in root.glob("*_stock_selection_by_trader.json"):
        (live_root / source_path.name).write_bytes(source_path.read_bytes())
    historical_payload = json.loads((root / "2026-01-02_stock_selection_by_trader.json").read_text(encoding="utf-8"))
    historical_payload["as_of_date"] = "2025-12-31"
    historical_payload["stock_selector_version_id"] = "lgbm_ranker__historical"
    (live_root / "2025-12-31_stock_selection_by_trader.json").write_text(
        json.dumps(historical_payload),
        encoding="utf-8",
    )
    (live_root / "2025-12-30_stock_selection_by_trader.json").write_text(
        json.dumps({"as_of_date": "2025-12-30", "stock_selection_by_trader": {}}),
        encoding="utf-8",
    )
    live_snapshot = build_stock_selection_quality_snapshot_from_live_selector_history(
        runtime_dir=tmp_path / "runtime_data",
        unified_root=tmp_path / "trad_data" / "unified",
        selector_version_id="lgbm_ranker__frozen_demo",
        mature_horizon_days_by_trader={"stable": 5},
        expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
        trader_types=["stable"],
        recent_mature_signal_days=2,
        topk=1,
    )
    live_payload = live_snapshot.to_dict()
    assert live_snapshot.source == "stock_selection_history_live_scores"
    assert live_snapshot.execution_mode == "live_selector_history_topk_posterior"
    assert live_payload["by_trader"]["stable"]["rank_ic_by_horizon"] == {}
    assert live_payload["metadata"]["score_semantics"] == "formal_selector_final_score"
    assert live_payload["metadata"]["all_requested_traders_mature"] is True
    assert live_payload["metadata"]["derived_readout_eligible"] is True

    mismatched_path = root / "2026-01-05_stock_selection_by_trader.json"
    mismatched_payload = json.loads(mismatched_path.read_text(encoding="utf-8"))
    mismatched_payload["stock_selection_by_trader"]["stable"]["diagnostics"]["label_version"] = "label_other_h5"
    mismatched_path.write_text(json.dumps(mismatched_payload), encoding="utf-8")
    with pytest.raises(ValueError, match="frozen_selector_snapshot_label_version_mismatch"):
        build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
            snapshot_root=root,
            unified_root=tmp_path / "trad_data" / "unified",
            selector_version_id="lgbm_ranker__frozen_demo",
            mature_horizon_days_by_trader={"stable": 5},
            expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
            trader_types=["stable"],
        )

    del mismatched_payload["stock_selection_by_trader"]["stable"]["diagnostics"]["label_version"]
    mismatched_path.write_text(json.dumps(mismatched_payload), encoding="utf-8")
    with pytest.raises(ValueError, match="frozen_selector_snapshot_label_version_missing"):
        build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
            snapshot_root=root,
            unified_root=tmp_path / "trad_data" / "unified",
            selector_version_id="lgbm_ranker__frozen_demo",
            mature_horizon_days_by_trader={"stable": 5},
            expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
            trader_types=["stable"],
        )


@pytest.mark.parametrize(
    "ranked_override",
    [None, {"ranked_score_schema_version": "invalid"}, {"ranked_scores": [1.0]},
     {"ranked_symbols": ["S0"] * 10}, {"ranked_symbols": [""] + [f"S{i}" for i in range(1, 10)]},
     {"ranked_scores": [float("nan")] + [float(i) for i in range(1, 10)]},
     {"ranked_scores": [None] + [float(i) for i in range(1, 10)]}],
)
def test_frozen_selector_snapshot_quality_uses_full_ranked_arrays_when_present(tmp_path, monkeypatch, ranked_override) -> None:
    projection_calls = []
    original_projection = quality_service._frozen_snapshot_ranked_rows

    def record_projection(*, payload, trader_type):
        projection_calls.append((payload["as_of_date"], trader_type))
        return original_projection(payload=payload, trader_type=trader_type)

    monkeypatch.setattr(quality_service, "_frozen_snapshot_ranked_rows", record_projection)
    root = tmp_path / "frozen_selector"
    root.mkdir(parents=True, exist_ok=True)
    unified_root = tmp_path / "trad_data" / "unified"
    raw_daily_dir = unified_root / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = [
        "20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112", "20260113",
    ]
    symbols = [f"S{index}" for index in range(10)]
    for day_index, ymd in enumerate(trading_days):
        rows = ["symbol,open,high,low"]
        for symbol_index, symbol in enumerate(symbols):
            open_price = (100.0 + symbol_index) * (1.0 + 0.001 * symbol_index * day_index)
            rows.append(f"{symbol},{open_price},{open_price + 1.0},{open_price - 1.0}")
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    _write_adj_factor_days(
        unified_root=unified_root,
        trading_days=trading_days,
        factor_by_day_and_symbol={
            ymd: {symbol: 1.0 for symbol in symbols}
            for ymd in trading_days
        },
    )
    (root / "2026-01-02_stock_selection_by_trader.json").write_text(
        json.dumps(
            {
                "as_of_date": "2026-01-02",
                "stock_selector_version_id": "lgbm_ranker__full_demo",
                "stock_selection_by_trader": {
                    "stable": {
                        "selected_symbols": ["S8", "S7"],
                        "scores": [8.0, 7.0],
                        "ranked_symbols": list(reversed(symbols)),
                        "ranked_scores": [float(index) for index in range(9, -1, -1)],
                        "ranked_score_schema_version": "v1_float_aligned",
                        **(ranked_override or {}),
                        "diagnostics": {
                            "feature_set_version": "feature_set_demo",
                            "training_profile_id": "profile_demo",
                            "label_version": "label_demo_stable_h5",
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    snapshot = build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
        snapshot_root=root,
        unified_root=unified_root,
        selector_version_id="lgbm_ranker__full_demo",
        mature_horizon_days_by_trader={"stable": 5},
        expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
        trader_types=["stable"],
        recent_mature_signal_days=1,
        topk=2,
    )

    payload = snapshot.to_dict()
    stable = payload["by_trader"]["stable"]
    assert projection_calls == [("2026-01-02", "stable")]
    if ranked_override is not None:
        assert stable["diagnostics"]["full_ranked_rows"] is False
        assert stable["rank_ic_by_horizon"] == {}
        assert stable["decile_spread_by_horizon"] == {}
        assert stable["topk_quality_by_horizon"]["5d"]["avg_return"] > 0.0
        return
    assert stable["diagnostics"]["metric_scope"] == "frozen_full_ranked_universe"
    assert stable["diagnostics"]["full_ranked_rows"] is True
    assert stable["candidate_pool_stats"]["avg_candidate_count"] == 10.0
    assert stable["rank_ic_by_horizon"]["5d"]["sample_days"] == 1
    assert stable["rank_ic_by_horizon"]["5d"]["coverage"] == 1.0
    assert stable["rank_ic_by_horizon"]["10d"]["sample_days"] == 0
    assert stable["rank_ic_by_horizon"]["10d"]["coverage"] == 0.0
    assert stable["decile_spread_by_horizon"]["5d"]["spread"] > 0.0
    assert (
        stable["topk_quality_by_horizon"]["5d"]["avg_return"]
        < stable["decile_spread_by_horizon"]["5d"]["top_decile_avg_return"]
    )
    assert stable["topk_quality_by_horizon"]["5d"]["excess_vs_candidate_pool"] > 0.0


@pytest.mark.parametrize("by_trader", [None, [], {"stable": None}, {"stable": []}])
def test_frozen_ranked_projection_rejects_non_mapping_trader_payload(by_trader) -> None:
    assert quality_service._frozen_snapshot_ranked_rows(
        payload={"stock_selection_by_trader": by_trader}, trader_type="stable",
    ) == []


@pytest.mark.parametrize("source", ["frozen", "live"])
@pytest.mark.parametrize(
    ("as_of_date", "expected_days", "expected_as_of"),
    [
        (None, 3, "2026-01-19"),
        ("2026-01-12", 1, "2026-01-12"),
        ("2026-01-13", 2, "2026-01-13"),
        ("2026-01-09", 0, ""),
        ("2026-01-18", 3, "2026-01-16"),
        ("2026-01-30", 3, "2026-01-19"),
    ],
)
def test_frozen_selector_snapshot_quality_zero_uses_all_mature_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, source: str,
    as_of_date: str | None, expected_days: int, expected_as_of: str,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    root = runtime_dir / "stock_selection_history" if source == "live" else tmp_path / "frozen_selector"
    root.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    trading_days = [
        "20260102", "20260105", "20260106", "20260107", "20260108", "20260109", "20260112", "20260113",
        "20260114", "20260115", "20260116", "20260119",
    ]
    for index, ymd in enumerate(trading_days, start=1):
        (raw_daily_dir / f"{ymd}_stock_daily.csv").write_text(
            "symbol,open,high,low\n"
            f"S1,{100 + index},{101 + index},{99 + index}\n"
            f"S2,{100 - index},{101 - index},{99 - index}\n",
            encoding="utf-8",
        )
    _write_adj_factor_days(unified_root=tmp_path / "trad_data" / "unified", trading_days=trading_days)
    for iso_date in ("2026-01-02", "2026-01-05", "2026-01-06"):
        (root / f"{iso_date}_stock_selection_by_trader.json").write_text(
            json.dumps(
                {
                    "as_of_date": iso_date,
                    "stock_selector_version_id": "lgbm_ranker__frozen_demo",
                    "stock_selection_by_trader": {
                        "stable": {
                            "selected_symbols": ["S1", "S2"],
                            "scores": [2.0, 1.0],
                            "diagnostics": {
                                "feature_set_version": "feature_set_demo",
                                "training_profile_id": "profile_demo",
                                "label_version": "label_demo_stable_h5",
                            },
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

    original_read_csv = quality_service.pd.read_csv

    def read_csv_with_cutoff(path, *args, **kwargs):
        if as_of_date is not None:
            assert Path(path).name[:8] <= as_of_date.replace("-", "")
        return original_read_csv(path, *args, **kwargs)

    monkeypatch.setattr(quality_service.pd, "read_csv", read_csv_with_cutoff)
    monkeypatch.setattr(quality_service, "_utc_now_iso", lambda: "2026-01-20T00:00:00Z")

    def build_snapshot() -> StockSelectionQualitySnapshot:
        if source == "live":
            return build_stock_selection_quality_snapshot_from_live_selector_history(
                runtime_dir=runtime_dir,
                unified_root=tmp_path / "trad_data" / "unified",
                as_of_date=as_of_date,
                selector_version_id="lgbm_ranker__frozen_demo",
                mature_horizon_days_by_trader={"stable": 5},
                expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
                recent_mature_signal_days=0,
                topk=1,
            )
        return build_stock_selection_quality_snapshot_from_frozen_selector_snapshots(
            snapshot_root=root,
            unified_root=tmp_path / "trad_data" / "unified",
            as_of_date=as_of_date,
            selector_version_id="lgbm_ranker__frozen_demo",
            mature_horizon_days_by_trader={"stable": 5},
            expected_label_versions_by_trader={"stable": "label_demo_stable_h5"},
            recent_mature_signal_days=0,
            topk=1,
        )

    if expected_days == 0:
        with pytest.raises(ValueError, match="no_mature_selected_rows"):
            build_snapshot()
        return
    snapshot = build_snapshot()

    payload = snapshot.to_dict()
    assert payload["as_of_date"] == expected_as_of
    mature_window = payload["metadata"]["recent_mature_window_by_trader"]["stable"]
    assert payload["metadata"]["recent_mature_signal_days_requested"] == 0
    assert mature_window["requested_signal_days"] == 0
    assert mature_window["mature_signal_days"] == expected_days
    assert payload["by_trader"]["stable"]["candidate_pool_stats"]["coverage_days"] == expected_days
    assert build_snapshot().to_dict() == payload
    paths = persist_stock_selection_quality_snapshot(
        runtime_dir=runtime_dir, snapshot=snapshot, update_last=False,
    )
    persisted = StockSelectionQualitySnapshot.from_dict(json.loads(Path(paths["history_path"]).read_text()))
    assert persisted.as_of_date == payload["as_of_date"]
    assert persisted.by_trader["stable"].candidate_pool_stats.coverage_days == expected_days


def test_build_stock_selection_quality_snapshot_from_training_manifest(tmp_path, monkeypatch) -> None:
    runtime_dir = tmp_path / "runtime_data"
    manifest_dir = runtime_dir / "stock_selection_lgbm_ranker"
    manifest_dir.mkdir(parents=True, exist_ok=True)
    models_dir = tmp_path / "models" / "stock_selection_lgbm_ranker"
    models_dir.mkdir(parents=True, exist_ok=True)
    raw_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    raw_daily_dir.mkdir(parents=True, exist_ok=True)
    (raw_daily_dir / "20260326_stock_daily.csv").write_text("symbol,open\nS1,101\n", encoding="utf-8")
    raw_index_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
    raw_index_dir.mkdir(parents=True, exist_ok=True)
    (raw_index_dir / "20260326_index_daily.csv").write_text("ts_code,open\n000300.SH,4000\n", encoding="utf-8")

    model_path = models_dir / "stable__demo.pkl"
    model_path.write_bytes(
        pickle.dumps(
            {
                "model": _FakePredictModel(),
                "feature_cols": ["return_5d", "pe_ttm"],
            }
        )
    )
    manifest_path = manifest_dir / "2026-03-26_lgbm_ranker_manifest__demo.json"
    manifest_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-03-26",
                "feature_set_version": "stock_selection_features_v5",
                "label_family_version": "label_v7",
                "training_profile_id": "profile_demo",
                "feature_cols": ["return_5d", "pe_ttm", "pb"],
                "train_window_months": 18,
                "val_window_months": 4,
                "test_window_months": 4,
                "train_window_bounds": {
                    "train_month_start": 202410,
                    "train_month_end": 202507,
                    "val_month_start": 202508,
                    "val_month_end": 202511,
                    "test_month_start": 202512,
                    "test_month_end": 202603,
                    "start_yyyymmdd": "20241001",
                    "end_yyyymmdd": "20260326",
                },
                "label_version_by_trader": {"stable": "label_demo"},
                "label_family_by_trader": {"stable": "quality_guard_v2"},
                "horizon_days_by_trader": {"stable": 5},
                "models": [
                    {
                        "trader_type": "stable",
                        "success": True,
                        "model_path": str(model_path),
                        "entry_delay_days": 1,
                        "commission": 0.00012,
                        "slippage": 0.0002,
                        "risk_adjusted_label": True,
                        "risk_adjusted_epsilon": 0.005,
                        "industry_neutral_label": True,
                        "tail_risk_threshold": 0.05,
                        "label_version": "label_demo",
                        "label_family": "quality_guard_v2",
                        "horizon_days": 5,
                        "effective_feature_cols": ["return_5d", "pe_ttm"],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def _fake_build_shared_scan(*, requests, progress_callback=None, market_env_model_version_id=""):
        _ = progress_callback
        _ = market_env_model_version_id
        x_val = np.column_stack([np.arange(10, dtype=float), np.arange(10, dtype=float) * 0.1])
        x_test = np.column_stack([np.arange(10, dtype=float), np.arange(10, dtype=float) * 0.2])
        return (
            {
                "stable": {
                    "parts_X": {"val": [x_val], "test": [x_test]},
                    "group_sizes": {"val": [10], "test": [10]},
                    "group_as_of_dates": {"val": ["2026-03-20"], "test": ["2026-03-26"]},
                    "future_return_parts": {
                        "val": {
                            "5d": [x_val[:, 0] * 0.01],
                            "10d": [x_val[:, 0] * 0.02],
                            "20d": [x_val[:, 0] * 0.03],
                            "60d": [x_val[:, 0] * 0.05],
                        },
                        "test": {
                            "5d": [x_test[:, 0] * 0.01],
                            "10d": [x_test[:, 0] * 0.02],
                            "20d": [x_test[:, 0] * 0.03],
                            "60d": [x_test[:, 0] * 0.05],
                        },
                    },
                    "future_max_drawdown_parts": {
                        "val": {
                            "5d": [x_val[:, 0] * 0.005 + 0.01],
                            "10d": [x_val[:, 0] * 0.006 + 0.01],
                            "20d": [x_val[:, 0] * 0.007 + 0.01],
                            "60d": [x_val[:, 0] * 0.008 + 0.01],
                        },
                        "test": {
                            "5d": [x_test[:, 0] * 0.005 + 0.02],
                            "10d": [x_test[:, 0] * 0.006 + 0.02],
                            "20d": [x_test[:, 0] * 0.007 + 0.02],
                            "60d": [x_test[:, 0] * 0.008 + 0.02],
                        },
                    },
                }
            },
            {"stable": {"success": True}},
        )

    monkeypatch.setattr(
        "zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service.build_ssot_ranker_datasets_shared_scan",
        _fake_build_shared_scan,
    )

    snapshot = build_stock_selection_quality_snapshot_from_training_manifest(
        runtime_dir=runtime_dir,
        unified_root=tmp_path / "trad_data" / "unified",
        manifest_path=manifest_path,
        trader_types=["stable"],
        topk=2,
    )
    payload = snapshot.to_dict()
    stable = payload["by_trader"]["stable"]

    assert payload["source"] == "training_manifest_full_features"
    assert payload["metadata"]["source_manifest_name"] == manifest_path.name
    assert payload["metadata"]["effective_feature_column_count_by_trader"] == {"stable": 2}
    assert stable["rank_ic_by_horizon"]["5d"]["sample_days"] == 2
    assert stable["rank_ic_by_horizon"]["60d"]["sample_days"] == 2
    assert stable["feature_group_ic_by_horizon"]["5d"]["ungrouped"]["feature_count"] == 2
    assert stable["feature_group_ic_by_horizon"]["60d"]["ungrouped"]["feature_count"] == 2
    assert stable["topk_quality_by_horizon"]["20d"]["avg_max_drawdown"] > 0.0
    assert stable["topk_quality_by_horizon"]["60d"]["worst_max_drawdown"] > stable["topk_quality_by_horizon"]["20d"]["worst_max_drawdown"]


def test_quality_rebuild_restores_universe_policy_without_changing_feature_contract() -> None:
    from zservices.training.stock_selection_quality_service import _build_shared_requests_from_manifest

    manifest = {
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "feature_cols": ["return_5d", "avg_amount_60d"],
        "universe_policy": {
            "policy_id": "historical_stock_pool_v1",
            "thresholds": {
                "float_cap_threshold_billion": 12.0,
                "avg_amount_threshold_wan": 5000.0,
                "price_threshold_yuan": 1.0,
            },
        },
        "train_window_bounds": {
            "train_month_start": 202601,
            "train_month_end": 202604,
            "val_month_start": 202605,
            "val_month_end": 202605,
            "test_month_start": 202606,
            "test_month_end": 202606,
            "start_yyyymmdd": "20260101",
            "end_yyyymmdd": "20260630",
        },
        "label_version_by_trader": {"trend": "label_demo"},
        "label_family_by_trader": {"trend": "raw_return_v1"},
        "horizon_days_by_trader": {"trend": 10},
        "dataset_stats_by_trader": {
            "trend": {
                "config": {
                    "start_yyyymmdd": "20251201",
                    "end_yyyymmdd": "20260731",
                    "feature_warmup_trading_days": 80,
                    "embargo_trading_days": 0,
                },
                "market_env_daily_facts_binding": {
                    "status": "ready",
                    "model_version_id": "market-env-frozen-v1",
                },
            }
        },
        "models": [
            {
                "trader_type": "trend",
                "success": True,
                "entry_delay_days": 1,
                "effective_feature_cols": ["return_5d"],
                "exact_split_date_ranges": {
                    "train": {"start": "2025-12-01", "end": "2026-07-02"},
                    "val": {"start": "2026-07-03", "end": "2026-07-09"},
                    "test": {"start": "2026-07-10", "end": "2026-07-16"},
                },
            }
        ],
    }

    requests, models, feature_cols = _build_shared_requests_from_manifest(
        manifest=manifest,
        trader_filter={"trend"},
    )

    cfg = requests[0].cfg
    assert feature_cols == ["return_5d", "avg_amount_60d"]
    assert cfg.feature_set_version == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert cfg.feature_cols == ("return_5d",)
    assert cfg.universe_policy_id == "historical_stock_pool_v1"
    assert cfg.stock_pool_avg_amount_threshold_wan == 5000.0
    assert cfg.start_yyyymmdd == "20251201"
    assert cfg.end_yyyymmdd == "20260731"
    assert cfg.feature_warmup_trading_days == 80
    assert cfg.embargo_trading_days == 0
    assert cfg.train_date_start == "2025-12-01"
    assert cfg.train_date_end == "2026-07-02"
    assert cfg.val_date_start == "2026-07-03"
    assert cfg.val_date_end == "2026-07-09"
    assert cfg.test_date_start == "2026-07-10"
    assert cfg.test_date_end == "2026-07-16"
    assert models["trend"]["market_env_model_version_id"] == "market-env-frozen-v1"


def test_manifest_universe_policy_is_separate_from_feature_columns() -> None:
    from zservices.training.lgbm_training_runtime_output_helpers import _build_manifest_universe_policy

    policy = _build_manifest_universe_policy(
        ds_by_trader={
            "stable": {
                "config": {
                    "feature_cols": ["return_5d", "avg_amount_60d"],
                    "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
                    "universe_policy_id": "historical_stock_pool_v1",
                    "stock_pool_thresholds": {
                        "float_cap_threshold_billion": 12.0,
                        "avg_amount_threshold_wan": 5000.0,
                        "price_threshold_yuan": 1.0,
                    },
                }
            },
            "trend": {
                "config": {
                    "feature_cols": ["return_5d", "avg_amount_60d"],
                    "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
                    "universe_policy_id": "historical_stock_pool_v1",
                    "stock_pool_thresholds": {
                        "float_cap_threshold_billion": 12.0,
                        "avg_amount_threshold_wan": 5000.0,
                        "price_threshold_yuan": 1.0,
                    },
                }
            },
        },
        trader_types=["stable", "trend"],
    )

    assert policy == {
        "policy_id": "historical_stock_pool_v1",
        "thresholds": {
            "float_cap_threshold_billion": 12.0,
            "avg_amount_threshold_wan": 5000.0,
            "price_threshold_yuan": 1.0,
        },
    }


def test_manifest_all_tradable_policy_omits_inactive_pool_thresholds() -> None:
    from zservices.training.lgbm_training_runtime_output_helpers import _build_manifest_universe_policy

    policy = _build_manifest_universe_policy(
        ds_by_trader={
            trader: {
                "config": {
                    "universe_policy_id": "all_tradable_v1",
                    "stock_pool_thresholds": {
                        "float_cap_threshold_billion": 12.0,
                        "avg_amount_threshold_wan": 5000.0,
                        "price_threshold_yuan": 1.0,
                    },
                }
            }
            for trader in ("stable", "trend")
        },
        trader_types=["stable", "trend"],
    )

    assert policy == {"policy_id": "all_tradable_v1", "thresholds": {}}
