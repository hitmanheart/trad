"""
文件路径：tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py
文件名：test_stock_selection_lgbm_ranker_ssot_dataset_service_v5.py
文件职责：
- 验证 v5 数据集构建不会把 market_env / sector_summary 的范围读取放大到“按股票重复构建”；
- 锁住 fix-ml-1 后的性能回归风险，避免 LGBM 正式训练再次异常拖慢。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pandas as pd
import pytest


def test_internal_dataset_helpers_keep_independent_shapes_and_rolling_facts() -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    first = ds._new_ranker_dataset_parts(feature_cols=("f1", "f2"))
    second = ds._new_ranker_dataset_parts(feature_cols=("f1", "f2"))
    assert first["feature_cols"] == ["f1", "f2"]
    assert set(first["parts_X"]) == {"train", "val", "test"}
    assert set(first["future_return_parts"]["train"]) == {"5d", "10d", "12d", "20d", "60d"}
    first["parts_X"]["train"].append("sentinel")
    assert second["parts_X"]["train"] == []

    state = ds._new_symbol_state(lookahead_days=5)
    ds._update_symbol_rolling_state(
        st=state,
        close=10.0,
        high=10.5,
        low=9.5,
        volume=100.0,
        raw_close=10.0,
        raw_amount=1000.0,
        use_adjusted_price=False,
        as_of_date="2025-01-01",
        price_factor=1.0,
        open_price=9.8,
    )
    ds._update_symbol_rolling_state(
        st=state,
        close=11.0,
        high=11.5,
        low=10.5,
        volume=120.0,
        raw_close=11.0,
        raw_amount=1320.0,
        use_adjusted_price=False,
        as_of_date="2025-01-02",
        price_factor=1.0,
        open_price=10.8,
    )
    assert state.prev_close == 11.0
    assert state.ret_sum_20 == pytest.approx(0.1)
    assert state.vol_sum_60 == pytest.approx(220.0)
    assert state.amt_sum_60 == pytest.approx(2320.0)


from pandas.errors import ParserError

_MARKET_ENV_PROBABILITY_JSON = (
    '{"high_volatility":0.05,"low_volatility":0.15,'
    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
)


def _mapping_or_empty(value: object) -> Mapping[str, object]:
    return value if isinstance(value, Mapping) else {}


def _sequence_or_empty(value: object) -> Sequence[object]:
    return value if isinstance(value, Sequence) and not isinstance(value, (str, bytes)) else ()


def _float_or_zero(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def test_ssot_ranker_dataset_config_default_feature_version_matches_formal_contract() -> None:
    from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FEATURE_SET_VERSION
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import SSOTRankerDatasetConfig

    cfg = SSOTRankerDatasetConfig()
    assert str(cfg.feature_set_version) == str(STOCK_SELECTION_LGBM_FEATURE_SET_VERSION)
    assert str(cfg.universe_policy_id) == "all_tradable_v1"


def test_exact_split_dates_override_month_ranges_and_drive_embargo() -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    cfg = ds.SSOTRankerDatasetConfig(
        train_date_start="2026-01-02",
        train_date_end="2026-06-30",
        val_date_start="2026-07-01",
        val_date_end="2026-07-03",
        test_date_start="2026-07-06",
        test_date_end="2026-07-10",
    )

    assert ds._split_of_as_of_date(cfg, "2026-06-30") == "train"
    assert ds._split_of_as_of_date(cfg, "2026-07-02") == "val"
    assert ds._split_of_as_of_date(cfg, "2026-07-08") == "test"
    assert ds._split_of_as_of_date(cfg, "2026-07-13") is None
    assert ds._build_purge_set(
        calendar_iso=["2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02"],
        boundary_month=202607,
        boundary_date=cfg.val_date_start,
        embargo_trading_days=1,
    ) == {"2026-06-30", "2026-07-01"}


def test_exact_split_dates_reject_incomplete_or_overlapping_ranges() -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    incomplete = ds.SSOTRankerDatasetConfig(train_date_start="2026-01-02")
    with pytest.raises(ValueError, match="explicit_split_dates_require_complete"):
        ds._split_of_as_of_date(incomplete, "2026-01-02")

    overlapping = ds.SSOTRankerDatasetConfig(
        train_date_start="2026-01-02",
        train_date_end="2026-06-30",
        val_date_start="2026-06-30",
        val_date_end="2026-07-03",
        test_date_start="2026-07-06",
        test_date_end="2026-07-10",
    )
    with pytest.raises(ValueError, match="explicit_split_dates_must_be_strictly_ordered"):
        ds._split_of_as_of_date(overlapping, "2026-06-30")

    fact_cache_seed = replace(
        overlapping,
        allow_overlapping_exact_split_ranges_for_fact_cache_seed=True,
    )
    assert ds._explicit_split_date_ranges(fact_cache_seed) is not None


def test_feature_warmup_prepends_only_recent_prior_trading_paths(tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    names = ["20260102", "20260105", "20260106", "20260107", "20260108"]
    for day in names:
        (tmp_path / f"{day}_stock_daily.csv").write_text("", encoding="utf-8")
    target = [tmp_path / "20260108_stock_daily.csv"]

    paths = ds._prepend_feature_warmup_paths(
        daily_dir=tmp_path,
        paths=target,
        warmup_trading_days=2,
    )

    assert [path.name[:8] for path in paths] == ["20260106", "20260107", "20260108"]


def test_load_structure_intent_symbol_readout_by_date_reads_same_day_scores(tmp_path: Path) -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _load_structure_intent_symbol_readout_by_date,
    )

    history_dir = tmp_path / "structure_intent_report_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    (history_dir / "demo.json").write_text(
        json.dumps(
            {
                "schema_version": "structure_intent_phase1a_probe_v2",
                "research_only": True,
                "formal_use_allowed": False,
                "facts_only": True,
                "inputs": {"symbol_scope": "stock_daily_symbols"},
                "results": {
                    "windows": [
                        {
                            "trade_date": "2026-05-12",
                            "symbol_readout_map": {
                                "000001.SZ": {
                                    "structure_scores": {
                                        "pullback_quality": 0.71,
                                        "distribution_risk_score": 0.22,
                                    }
                                }
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out = _load_structure_intent_symbol_readout_by_date(tmp_dir=tmp_path)

    assert out["2026-05-12"]["000001.SZ"]["structure_scores"]["pullback_quality"] == 0.71
    assert out["2026-05-12"]["000001.SZ"]["structure_scores"]["distribution_risk_score"] == 0.22


def test_load_structure_intent_rejects_new_report_without_narrow_lgbm_contract(tmp_path: Path) -> None:
    from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
        _load_structure_intent_symbol_readout_by_date,
    )

    history_dir = tmp_path / "structure_intent_report_history"
    history_dir.mkdir(parents=True, exist_ok=True)
    (history_dir / "unapproved.json").write_text(
        json.dumps(
            {
                "schema_version": "structure_intent_phase1a_probe_v3",
                "research_only": True,
                "formal_use_allowed": False,
                "facts_only": True,
                "inputs": {"symbol_scope": "stock_daily_symbols"},
                "results": {
                    "windows": [
                        {
                            "trade_date": "2026-05-12",
                            "symbol_readout_map": {"000001.SZ": {"structure_scores": {"pullback_quality": 0.71}}},
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    assert _load_structure_intent_symbol_readout_by_date(tmp_dir=tmp_path) == {}


def test_load_structure_intent_symbol_readout_ignores_legacy_root_for_lgbm(monkeypatch, tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    runtime_tmp = tmp_path / "runtime_data" / "tmp"
    default_history = runtime_tmp / "structure_intent_report_history"
    fullscope_history = runtime_tmp / "structure_intent_fullscope" / "structure_intent_report_history"
    default_history.mkdir(parents=True, exist_ok=True)
    fullscope_history.mkdir(parents=True, exist_ok=True)
    (default_history / "candidate_scope.json").write_text(
        json.dumps(
            {
                "schema_version": "structure_intent_phase1a_probe_v2",
                "research_only": True,
                "formal_use_allowed": False,
                "facts_only": True,
                "inputs": {"symbol_scope": "stock_daily_symbols"},
                "results": {
                    "windows": [
                        {
                            "trade_date": "2026-05-12",
                            "symbol_readout_map": {
                                "000001.SZ": {"structure_scores": {"pullback_quality": 0.11}},
                                "000003.SZ": {"structure_scores": {"pullback_quality": 0.19}},
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (fullscope_history / "fullscope.json").write_text(
        json.dumps(
            {
                "schema_version": "structure_intent_phase1a_probe_v2",
                "research_only": True,
                "formal_use_allowed": False,
                "facts_only": True,
                "inputs": {"symbol_scope": "stock_daily_symbols"},
                "results": {
                    "windows": [
                        {
                            "trade_date": "2026-05-12",
                            "symbol_readout_map": {
                                "000001.SZ": {"structure_scores": {"pullback_quality": 0.71}},
                                "000002.SZ": {"structure_scores": {"pullback_quality": 0.64}},
                            },
                        }
                    ]
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    class _FakePathManager:
        def get_runtime_dir(self) -> Path:
            return tmp_path / "runtime_data"

    monkeypatch.setattr(ds, "PathManager", _FakePathManager)

    out = ds._load_structure_intent_symbol_readout_by_date()

    assert out["2026-05-12"]["000001.SZ"]["structure_scores"]["pullback_quality"] == 0.71
    assert out["2026-05-12"]["000002.SZ"]["structure_scores"]["pullback_quality"] == 0.64
    assert "000003.SZ" not in out["2026-05-12"]


def _write_csv(path: Path, df: pd.DataFrame) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def test_historical_stock_pool_uses_raw_amount_without_changing_model_feature_contract(tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    share_capital_dir = tmp_path / "share_capital"
    _write_csv(
        share_capital_dir / "20250102_share_capital.csv",
        pd.DataFrame(
            [
                {"symbol": "LIQUID.SZ", "float_market_value": 200000.0},
                {"symbol": "TINY.SZ", "float_market_value": 1000.0},
                {"symbol": "ILLQ.SZ", "float_market_value": 200000.0},
                {"symbol": "CHEAP.SZ", "float_market_value": 200000.0},
                {"symbol": "ST.SZ", "float_market_value": 200000.0},
            ]
        ),
    )
    evaluator = ds._HistoricalStockPoolEvaluator(
        st_intervals_by_symbol={"ST.SZ": [("20240101", "99991231", "20240101")]},
        namechange_covered_symbols={"LIQUID.SZ", "TINY.SZ", "ILLQ.SZ", "CHEAP.SZ", "ST.SZ"},
        share_capital_dir=share_capital_dir,
        float_cap_threshold_billion=12.0,
        avg_amount_threshold_wan=5000.0,
        price_threshold_yuan=1.0,
        amount_history_by_symbol={},
    )
    day = pd.DataFrame(
        [
            # Synthetic close * volume is only 100. The pool must use raw amount=6000 instead.
            {"symbol": "LIQUID.SZ", "close": 10.0, "volume": 10.0, "amount": 6000.0},
            {"symbol": "TINY.SZ", "close": 10.0, "volume": 1000.0, "amount": 6000.0},
            {"symbol": "ILLQ.SZ", "close": 10.0, "volume": 1000.0, "amount": 100.0},
            {"symbol": "CHEAP.SZ", "close": 0.8, "volume": 1000.0, "amount": 6000.0},
            {"symbol": "ST.SZ", "close": 10.0, "volume": 1000.0, "amount": 6000.0},
        ]
    )

    eligible, diag = evaluator.eligible_symbols(df_day=day, as_of_yyyymmdd="20250102")

    assert eligible == {"LIQUID.SZ"}
    assert diag["excluded_by_reason"] == {
        "missing_namechange_coverage": 0,
        "st": 1,
        "float_cap": 1,
        "avg_amount": 1,
        "price": 1,
    }
    # The evaluator maintains its own raw-amount state and never has access to model feature columns.
    assert list(evaluator.amount_history_by_symbol["LIQUID.SZ"]) == [6000.0]


def test_historical_stock_pool_requires_share_capital_coverage(monkeypatch, tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    namechange_dir = tmp_path / "namechange"
    share_capital_dir = tmp_path / "share_capital"
    _write_csv(
        namechange_dir / "stock_namechange_20250102.csv",
        pd.DataFrame(
            [
                {
                    "ts_code": "LIQUID.SZ",
                    "name": "Liquid",
                    "start_date": "20240101",
                    "end_date": "",
                    "ann_date": "20240101",
                }
            ]
        ),
    )
    daily_path = tmp_path / "20250102_stock_daily.csv"
    _write_csv(daily_path, pd.DataFrame([{"symbol": "LIQUID.SZ", "amount": 6000.0}]))
    monkeypatch.setattr(ds, "_resolve_stock_namechange_dir", lambda: namechange_dir)
    monkeypatch.setattr(ds, "_resolve_share_capital_daily_snapshot_dir", lambda: share_capital_dir)

    evaluator, diag = ds._build_historical_stock_pool_evaluator(
        cfg=ds.SSOTRankerDatasetConfig(universe_policy_id="historical_stock_pool_v1"),
        daily_paths_before_window=[],
        daily_paths_in_window=[daily_path],
    )

    assert evaluator is None
    assert diag["status"] == "not_ready"
    assert diag["reason"] == "historical_share_capital_snapshot_missing"
    assert diag["missing_snapshot_dates"] == ["20250102"]


def test_historical_namechange_snapshot_is_capped_at_replay_date(tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    namechange_dir = tmp_path / "namechange"
    for snapshot in ("20260716", "20260731"):
        _write_csv(
            namechange_dir / f"stock_namechange_{snapshot}.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": "000001.SZ",
                        "name": "Normal",
                        "start_date": "20200101",
                        "end_date": "",
                        "ann_date": "20200101",
                    }
                ]
            ),
        )

    _, covered, diag = ds._load_historical_st_intervals(
        namechange_dir=namechange_dir,
        as_of_yyyymmdd="20260720",
    )

    assert covered == {"000001.SZ"}
    assert diag["status"] == "ok"
    assert diag["snapshot_yyyymmdd"] == "20260716"
    assert diag["snapshot_relation"] == "historical"


def test_historical_namechange_snapshot_missing_before_replay_date_is_not_ready(tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    namechange_dir = tmp_path / "namechange"
    _write_csv(
        namechange_dir / "stock_namechange_20260731.csv",
        pd.DataFrame(
            [
                {
                    "ts_code": "000001.SZ",
                    "name": "Normal",
                    "start_date": "20200101",
                    "end_date": "",
                    "ann_date": "20200101",
                }
            ]
        ),
    )

    intervals, covered, diag = ds._load_historical_st_intervals(
        namechange_dir=namechange_dir,
        as_of_yyyymmdd="20260720",
    )

    assert intervals == {}
    assert covered == set()
    assert diag["status"] == "missing"
    assert diag["reason"] == "no_namechange_snapshot_at_or_before_as_of"


def _prepare_minimal_ranker_raw_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path, list[str], list[str]]:
    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=75, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.2 + i * 0.01,
                        "low": 9.8 + i * 0.01,
                        "close": 10.0 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 100000.0 + i * 100.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(basic_dir / "stock_basic_20250101.csv", pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols]))
    return daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds


def _prepare_label_date_alignment_fixture(tmp_path: Path) -> tuple[Path, list[str], list[str], int]:
    daily_dir = tmp_path / "raw" / "stock" / "stock_daily" / "daily"
    symbols = ["000001.SZ", "000002.SZ", "000003.SZ"]
    dates = pd.date_range("2025-01-01", periods=75, freq="D")
    ymds = [day.strftime("%Y%m%d") for day in dates]
    gap_day_index = 65

    for day_index, ymd in enumerate(ymds):
        day_symbols = symbols[:-1] if day_index == gap_day_index else symbols
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": symbol,
                        "open": 10.0 + day_index * 0.01,
                        "high": 10.2 + day_index * 0.01,
                        "low": 9.8 + day_index * 0.01,
                        "close": 10.0 + day_index * 0.01,
                        "volume": 1000.0 + float(day_index),
                        "amount": 100000.0 + day_index * 100.0,
                    }
                    for symbol in day_symbols
                ]
            ),
        )
    return daily_dir, symbols, ymds, gap_day_index


def _install_label_date_alignment_fixture(monkeypatch, tmp_path: Path):  # noqa: ANN202
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, symbols, ymds, gap_day_index = _prepare_label_date_alignment_fixture(tmp_path)
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: empty_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: empty_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: empty_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="raw_return_v1",
        feature_set_version="stock_selection_features_v1",
        feature_cols=("avg_amount_60d", "avg_volume_60d", "return_5d"),
        entry_delay_days=1,
        horizon_days=3,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )
    return ds, cfg, symbols, ymds, gap_day_index


def test_iter_ssot_groups_rejects_symbol_label_after_missing_global_day(monkeypatch, tmp_path: Path) -> None:
    ds, cfg, symbols, ymds, gap_day_index = _install_label_date_alignment_fixture(monkeypatch, tmp_path)

    iterator, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [1 if value > 0.0 else 0 for value in ys],
        include_splits=("train",),
    )
    groups = {str(group["as_of_date"]): list(group["symbols"]) for group in iterator}
    lookahead = ds._effective_label_lookahead_trading_days(cfg=cfg)
    first_misaligned_emit_index = gap_day_index - lookahead + 1
    first_recovered_emit_index = gap_day_index + 1

    for emit_index in range(first_misaligned_emit_index, first_recovered_emit_index):
        assert symbols[-1] not in groups[pd.Timestamp(ymds[emit_index]).strftime("%Y-%m-%d")]
    assert symbols[-1] in groups[pd.Timestamp(ymds[first_recovered_emit_index]).strftime("%Y-%m-%d")]
    assert int(stats["dropped_rows"]["missing_label"]) >= lookahead


def test_iter_ssot_groups_uses_requested_label_window_after_long_history(monkeypatch, tmp_path: Path) -> None:
    ds, cfg, symbols, ymds, _gap_day_index = _install_label_date_alignment_fixture(monkeypatch, tmp_path)
    cfg = replace(cfg, horizon_days=10)
    encoded_label_groups: list[list[float]] = []

    def _capture_labels(values: list[float]) -> list[int]:
        encoded_label_groups.append(list(values))
        return [0 for _ in values]

    iterator, _stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=_capture_labels,
        include_splits=("train",),
    )
    groups = list(iterator)
    last_group = groups[-1]
    symbol_index = list(last_group["symbols"]).index(symbols[0])
    actual_label = encoded_label_groups[-1][symbol_index]
    emit_index = ymds.index(pd.Timestamp(str(last_group["as_of_date"])).strftime("%Y%m%d"))
    entry_open = 10.0 + (emit_index + 1) * 0.01
    exit_open = 10.0 + (emit_index + 11) * 0.01

    assert actual_label == pytest.approx(exit_open / entry_open - 1.0)


def test_shared_scan_rejects_symbol_label_after_missing_global_day(monkeypatch, tmp_path: Path) -> None:
    ds, cfg, symbols, ymds, gap_day_index = _install_label_date_alignment_fixture(monkeypatch, tmp_path)

    parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="trend",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if value > 0.0 else 0 for value in ys],
                include_splits=("train",),
            )
        ]
    )
    trend_parts = _mapping_or_empty(parts_by_trader["trend"])
    dates = _sequence_or_empty(_mapping_or_empty(trend_parts["group_as_of_dates"])["train"])
    symbol_groups = _sequence_or_empty(_mapping_or_empty(trend_parts["group_symbols"])["train"])
    groups = {str(date): list(_sequence_or_empty(group)) for date, group in zip(dates, symbol_groups, strict=True)}
    lookahead = ds._effective_label_lookahead_trading_days(cfg=cfg)
    first_misaligned_emit_index = gap_day_index - lookahead + 1
    first_recovered_emit_index = gap_day_index + 1

    for emit_index in range(first_misaligned_emit_index, first_recovered_emit_index):
        assert symbols[-1] not in groups[pd.Timestamp(ymds[emit_index]).strftime("%Y-%m-%d")]
    assert symbols[-1] in groups[pd.Timestamp(ymds[first_recovered_emit_index]).strftime("%Y-%m-%d")]
    assert int(stats_by_trader["trend"]["dropped_rows"]["missing_label"]) >= lookahead


class _StockBehaviorProviderInitCounter:
    init_count = 0


def _install_v6_aux_dependencies(
    monkeypatch,
    *,
    symbols: list[str],
) -> tuple[type[_StockBehaviorProviderInitCounter], dict[str, int]]:
    market_env_calls = {"count": 0}

    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context", lambda: {"status": "ready", "model_version_id": "mv_test"})

    def _fake_load_market_env_daily_facts_frame(*, index_symbol, model_version_id, lookback_days, required_start_date=None, required_end_date=None):  # noqa: ANN001
        _ = index_symbol, model_version_id, lookback_days
        market_env_calls["count"] += 1
        idx = pd.date_range(str(required_start_date), str(required_end_date), freq="D")
        frame = pd.DataFrame(
            {
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * len(idx),
                "market_env_confidence": [0.7] * len(idx),
                "market_trend_direction": ["up"] * len(idx),
                "market_trend_strength": [0.6] * len(idx),
                "market_volatility_state": ["low"] * len(idx),
            },
            index=idx.normalize(),
        )
        return frame, {"status": "ready"}

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        _fake_load_market_env_daily_facts_frame,
    )
    monkeypatch.setattr(
        "share.utils.fina_indicator_pit.build_fina_indicator_pit_snapshot",
        lambda as_of_date: pd.DataFrame(
            [
                {
                    "symbol": sym,
                    "roe": 0.1,
                    "gross_margin": 0.2,
                    "debt_to_assets": 0.3,
                    "ocf_to_or": 0.4,
                    "current_ratio": 1.5,
                }
                for sym in symbols
            ]
        ),
    )

    class _FakeStockBehaviorProvider(_StockBehaviorProviderInitCounter):
        init_count = 0

        def __init__(self) -> None:
            type(self).init_count += 1

        def _load_day(self, trade_date: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.11,
                        "gap_up_freq_20d": 0.12,
                        "limit_up_like_freq_60d": 0.13,
                        "long_upper_shadow_freq_20d": 0.14,
                        "long_lower_shadow_freq_20d": 0.15,
                        "turnover_spike_freq_20d": 0.16,
                        "return_skew_20d": 0.17,
                        "crash_tail_ratio_20d": 0.18,
                        "volume_ratio_10d": 1.25,
                        "relative_strength_20d": 0.21,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        industry_flow_balance_ratio = 0.04
        industry_net_amount_per_company = 0.05
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.06
        concept_flow_balance_ratio = 0.07
        concept_net_amount_per_company = 0.08

    class _FakeSectorFeatureProvider:
        init_count = 0

        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm
            type(self).init_count += 1

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = member_date
            idx = pd.date_range(start=pd.Timestamp(start_date), end=pd.Timestamp(end_date), freq="D")
            return pd.DataFrame(
                {
                    "sector_heat_strength": [0.3] * len(idx),
                    "sector_heat_persistence": [0.2] * len(idx),
                    "sector_breadth_ratio": [0.6] * len(idx),
                    "sector_concentration_hhi": [0.1] * len(idx),
                    "industry_moneyflow_strength": [0.2] * len(idx),
                    "concept_moneyflow_strength": [0.2] * len(idx),
                },
                index=idx.normalize(),
            )

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            return _FakeSectorFeature()

    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", _FakeSectorFeatureProvider)
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())
    return _FakeStockBehaviorProvider, market_env_calls


def test_iter_ssot_cross_section_ranker_groups_v5_reuses_range_loads(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=75, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.2 + i * 0.01,
                        "low": 9.8 + i * 0.01,
                        "close": 10.0 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 100000.0 + i * 100.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(basic_dir / "stock_basic_20250101.csv", pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols]))

    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    monkeypatch.setattr(
        "share.utils.fina_indicator_pit.build_fina_indicator_pit_snapshot",
        lambda as_of_date: pd.DataFrame(
            [
                {
                    "symbol": sym,
                    "roe": 0.1,
                    "gross_margin": 0.2,
                    "debt_to_assets": 0.3,
                    "ocf_to_or": 0.4,
                    "current_ratio": 1.5,
                }
                for sym in symbols
            ]
        ),
    )

    market_env_calls = {"count": 0}

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "mv_test"},
    )

    def _fake_load_market_env_daily_facts_frame(*, index_symbol, model_version_id, lookback_days, required_start_date=None, required_end_date=None):  # noqa: ANN001
        _ = index_symbol, model_version_id, lookback_days
        market_env_calls["count"] += 1
        idx = pd.date_range(str(required_start_date), str(required_end_date), freq="D")
        frame = pd.DataFrame(
            {
                "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * len(idx),
                "market_env_confidence": [0.7] * len(idx),
                "market_trend_direction": ["up"] * len(idx),
                "market_trend_strength": [0.6] * len(idx),
                "market_volatility_state": ["low"] * len(idx),
            },
            index=idx.normalize(),
        )
        return frame, {"status": "ready"}

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        _fake_load_market_env_daily_facts_frame,
    )

    class _FakeStockBehaviorProvider:
        def __init__(self) -> None:
            self.calls = 0

        def _load_day(self, trade_date: str) -> pd.DataFrame:
            self.calls += 1
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.1,
                        "gap_up_freq_20d": 0.1,
                        "limit_up_like_freq_60d": 0.1,
                        "long_upper_shadow_freq_20d": 0.1,
                        "long_lower_shadow_freq_20d": 0.1,
                        "turnover_spike_freq_20d": 0.1,
                        "return_skew_20d": 0.1,
                        "crash_tail_ratio_20d": 0.1,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.04

    class _FakeSectorFeatureProvider:
        init_count = 0
        warmup_count = 0
        summary_count = 0
        feature_count = 0

        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm
            type(self).init_count += 1

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date
            type(self).warmup_count += 1

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = member_date
            type(self).summary_count += 1
            idx = pd.date_range(start=pd.Timestamp(start_date), end=pd.Timestamp(end_date), freq="D")
            return pd.DataFrame(
                {
                    "sector_heat_strength": [0.3] * len(idx),
                    "sector_heat_persistence": [0.2] * len(idx),
                    "sector_breadth_ratio": [0.6] * len(idx),
                    "sector_concentration_hhi": [0.1] * len(idx),
                    "industry_moneyflow_strength": [0.2] * len(idx),
                    "concept_moneyflow_strength": [0.2] * len(idx),
                },
                index=idx.normalize(),
            )

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            type(self).feature_count += 1
            return _FakeSectorFeature()

    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.SectorFeatureProvider",
        _FakeSectorFeatureProvider,
    )
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: object(),
    )

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v5",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "industry_code",
            "margin_balance_ratio",
            "roe",
            "ma_spread_5_20",
            "sector_pct_change",
            "sector_heat_strength",
            "market_env_confidence",
            "amplitude_mean_20d",
        ),
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    it, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
    )

    first = next(iter(it))
    assert bool(stats.get("success", True)) is True
    assert isinstance(first["X"], np.ndarray)
    assert first["X"].shape[1] == len(cfg.feature_cols)
    assert _FakeSectorFeatureProvider.init_count == 1
    assert _FakeSectorFeatureProvider.summary_count == 1
    assert market_env_calls["count"] == 1


def test_multi_horizon_dataset_waits_for_the_longest_label_outcome(tmp_path: Path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="explorer_repair_horizon_confirmation_v1",
        entry_delay_days=1,
        horizon_days=5,
        embargo_trading_days=6,
    )

    assert ds._effective_label_lookahead_trading_days(cfg=cfg) == 61
    assert ds._effective_dataset_embargo_trading_days(cfg=cfg) == 61
    stats = ds._init_ranker_dataset_stats(
        cfg=cfg,
        daily_dir=tmp_path,
        snapshot_days=0,
        lookahead=ds._effective_label_lookahead_trading_days(cfg=cfg),
        purge_set_days=0,
    )
    assert stats["config"]["label_maturity_horizon_days"] == 60
    assert stats["config"]["effective_label_lookahead_trading_days"] == 61


def test_multi_horizon_future_returns_share_the_emitted_signal_anchor() -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    outcomes = ds._calc_r1_future_returns_from_open_hist(
        open_hist=[100.0 + float(day) for day in range(61)],
        entry_delay_days=1,
        label_lookahead_days=61,
        commission=0.0,
        slippage=0.0,
    )

    assert outcomes[5] == pytest.approx(0.05)
    assert outcomes[20] == pytest.approx(0.20)
    assert outcomes[60] == pytest.approx(0.60)
    short_label_outcomes = ds._calc_r1_future_returns_from_open_hist(
        open_hist=[100.0 + float(day) for day in range(61)],
        entry_delay_days=1,
        label_lookahead_days=6,
        commission=0.0,
        slippage=0.0,
    )
    assert short_label_outcomes[5] == pytest.approx(160.0 / 155.0 - 1.0)
    assert np.isnan(short_label_outcomes[20])


def test_iter_ssot_cross_section_ranker_groups_v5_reports_progress_and_reuses_fina_provider(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=75, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.2 + i * 0.01,
                        "low": 9.8 + i * 0.01,
                        "close": 10.0 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 100000.0 + i * 100.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(basic_dir / "stock_basic_20250101.csv", pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols]))

    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    class _FakeFinaProvider:
        init_count = 0
        build_count = 0

        def __init__(self) -> None:
            type(self).init_count += 1

        def build_snapshot_frame(self, *, as_of_date: str) -> pd.DataFrame:
            _ = as_of_date
            type(self).build_count += 1
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "roe": 0.1,
                        "gross_margin": 0.2,
                        "debt_to_assets": 0.3,
                        "ocf_to_or": 0.4,
                        "current_ratio": 1.5,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("share.utils.fina_indicator_pit.FinaIndicatorPitProvider", _FakeFinaProvider)
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "mv_test"},
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        lambda **kwargs: (
            pd.DataFrame(
                {
                    "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * 75,
                    "market_env_confidence": [0.7] * 75,
                    "market_trend_direction": ["up"] * 75,
                    "market_trend_strength": [0.6] * 75,
                    "market_volatility_state": ["low"] * 75,
                },
                index=pd.date_range("2025-01-01", periods=75, freq="D").normalize(),
            ),
            {"status": "ready"},
        ),
    )

    class _FakeStockBehaviorProvider:
        def _load_day(self, trade_date: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.1,
                        "gap_up_freq_20d": 0.1,
                        "limit_up_like_freq_60d": 0.1,
                        "long_upper_shadow_freq_20d": 0.1,
                        "long_lower_shadow_freq_20d": 0.1,
                        "turnover_spike_freq_20d": 0.1,
                        "return_skew_20d": 0.1,
                        "crash_tail_ratio_20d": 0.1,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.04

    class _FakeSectorFeatureProvider:
        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = start_date, end_date, member_date
            idx = pd.date_range("2025-01-01", periods=75, freq="D")
            return pd.DataFrame(
                {
                    "sector_heat_strength": [0.3] * len(idx),
                    "sector_heat_persistence": [0.2] * len(idx),
                    "sector_breadth_ratio": [0.6] * len(idx),
                    "sector_concentration_hhi": [0.1] * len(idx),
                    "industry_moneyflow_strength": [0.2] * len(idx),
                    "concept_moneyflow_strength": [0.2] * len(idx),
                },
                index=idx.normalize(),
            )

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            return _FakeSectorFeature()

    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", _FakeSectorFeatureProvider)
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())

    progress_events: list[dict[str, object]] = []
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v5",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "industry_code",
            "margin_balance_ratio",
            "roe",
            "ma_spread_5_20",
            "sector_pct_change",
            "sector_heat_strength",
            "market_env_confidence",
            "amplitude_mean_20d",
        ),
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    it, _stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
        progress_callback=lambda evt: progress_events.append(dict(evt)),
        progress_interval_days=10,
    )

    first = next(iter(it))
    assert isinstance(first["X"], np.ndarray)
    assert _FakeFinaProvider.init_count == 1
    assert _FakeFinaProvider.build_count >= 10
    assert progress_events
    assert str(progress_events[0]["phase"]) == "dataset_build"
    phase_progress_pct = progress_events[-1]["phase_progress_pct"]
    assert isinstance(phase_progress_pct, int | float)
    assert float(phase_progress_pct) > 0.0


def test_build_ssot_ranker_datasets_shared_scan_reuses_shared_loads_for_two_traders(monkeypatch, tmp_path) -> None:
    from hashlib import sha256

    from share.utils.fina_indicator_pit import FinaIndicatorPitProvider
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    raw_root = tmp_path / "raw"
    daily_dir = raw_root / "stock" / "stock_daily" / "daily"
    fundamental_dir = raw_root / "stock" / "fundamental" / "daily"
    margin_dir = raw_root / "stock" / "margin" / "daily"
    basic_dir = raw_root / "stock" / "basic"

    symbols = ["000001.SZ", "000002.SZ"]
    dates = pd.date_range("2025-01-01", periods=90, freq="D")
    ymds = [d.strftime("%Y%m%d") for d in dates]

    for i, ymd in enumerate(ymds):
        _write_csv(
            daily_dir / f"{ymd}_stock_daily.csv",
            pd.DataFrame(
                [
                    {
                        "trade_date": int(ymd),
                        "symbol": sym,
                        "open": 10.0 + i * 0.01,
                        "high": 10.3 + i * 0.01,
                        "low": 9.7 + i * 0.01,
                        "close": 10.1 + i * 0.01,
                        "volume": 1000.0 + (i % 5) * 10.0,
                        "amount": 100000.0 + i * 100.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            fundamental_dir / f"{ymd}_fundamental.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "pe_ttm": 10.0,
                        "pb": 1.2,
                        "ps_ttm": 2.3,
                        "dv_ttm": 0.5,
                        "total_mv": 1000.0,
                        "circ_mv": 100.0,
                        "turnover_rate_f": 3.0,
                    }
                    for sym in symbols
                ]
            ),
        )
        _write_csv(
            margin_dir / f"{ymd}_margin.csv",
            pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "margin_balance": 10.0,
                        "margin_buy": 100.0 + float(i),
                    }
                    for sym in symbols
                ]
            ),
        )

    _write_csv(basic_dir / "stock_basic_20250101.csv", pd.DataFrame([{"ts_code": sym, "industry": "银行"} for sym in symbols]))

    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    quarterly_path = tmp_path / "stock/fina_indicator/quarterly/2024Q4_fina_indicator.csv"
    quarterly = pd.DataFrame(
        [
            {
                "ts_code": sym,
                "ann_date": ymds[0],
                "end_date": "20241231",
                "roe": 0.1,
                "gross_margin": 0.2,
                "debt_to_assets": 0.3,
                "ocf_to_or": 0.4,
                "current_ratio": 1.5,
            }
            for sym in symbols
        ]
    )
    _write_csv(quarterly_path, quarterly)

    class _FixtureFinaProvider(FinaIndicatorPitProvider):
        init_count = 0

        def __init__(self) -> None:
            type(self).init_count += 1
            super().__init__(data_root=tmp_path)

    monkeypatch.setattr("share.utils.fina_indicator_pit.FinaIndicatorPitProvider", _FixtureFinaProvider)
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "mv_test"},
    )

    market_env_calls = {"count": 0}

    def _fake_load_market_env_daily_facts_frame(**kwargs):  # noqa: ANN001
        market_env_calls["count"] += 1
        idx = pd.date_range(str(kwargs["required_start_date"]), str(kwargs["required_end_date"]), freq="D")
        return (
            pd.DataFrame(
                {
                    "market_env_probability_distribution_json": [_MARKET_ENV_PROBABILITY_JSON] * len(idx),
                    "market_env_probability_top1": np.linspace(0.2, 0.9, len(idx)),
                    "market_env_confidence": np.linspace(0.2, 0.9, len(idx)),
                    "market_trend_direction": ["up"] * len(idx),
                    "market_trend_strength": [0.6] * len(idx),
                    "market_volatility_state": ["low"] * len(idx),
                },
                index=idx.normalize(),
            ),
            {"status": "ready", "model_version_id": "mv_test"},
        )

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        _fake_load_market_env_daily_facts_frame,
    )

    class _FakeStockBehaviorProvider:
        init_count = 0
        load_count = 0

        def __init__(self) -> None:
            type(self).init_count += 1

        def _load_day(self, trade_date: str) -> pd.DataFrame:
            _ = trade_date
            type(self).load_count += 1
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.1,
                        "gap_up_freq_20d": 0.1,
                        "limit_up_like_freq_60d": 0.1,
                        "long_upper_shadow_freq_20d": 0.1,
                        "long_lower_shadow_freq_20d": 0.1,
                        "turnover_spike_freq_20d": 0.1,
                        "return_skew_20d": 0.1,
                        "crash_tail_ratio_20d": 0.1,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.04

    class _FakeSectorFeatureProvider:
        init_count = 0
        warmup_count = 0
        summary_count = 0
        feature_count = 0

        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm
            type(self).init_count += 1

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date
            type(self).warmup_count += 1

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = member_date
            type(self).summary_count += 1
            idx = pd.date_range(start=pd.Timestamp(start_date), end=pd.Timestamp(end_date), freq="D")
            return pd.DataFrame(
                {
                    "sector_heat_strength": [0.3] * len(idx),
                    "sector_heat_persistence": [0.2] * len(idx),
                    "sector_breadth_ratio": [0.6] * len(idx),
                    "sector_concentration_hhi": [0.1] * len(idx),
                    "industry_moneyflow_strength": [0.2] * len(idx),
                    "concept_moneyflow_strength": [0.2] * len(idx),
                },
                index=idx.normalize(),
            )

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            type(self).feature_count += 1
            return _FakeSectorFeature()

    monkeypatch.setattr(
        "zservices.sector.sector_feature_provider.SectorFeatureProvider",
        _FakeSectorFeatureProvider,
    )
    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        lambda: object(),
    )

    feature_cols = (
        "avg_amount_60d",
        "avg_volume_60d",
        "volatility_20d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "atr_20d",
        "pe_ttm",
        "pb",
        "industry_code",
        "margin_balance_ratio",
        "roe",
        "ma_spread_5_20",
        "sector_pct_change",
        "sector_heat_strength",
        "market_env_probability_top1",
        "amplitude_mean_20d",
    )
    cfg_stable = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v5",
        feature_cols=feature_cols,
        horizon_days=12,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )
    cfg_trend = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v5",
        feature_cols=feature_cols[:-2],
        horizon_days=5,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    requests = [
        ds.SharedTraderDatasetRequest(
            trader_type="stable",
            cfg=cfg_stable,
            encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
            include_splits=("train",),
        ),
        ds.SharedTraderDatasetRequest(
            trader_type="trend",
            cfg=cfg_trend,
            encode_relevance=lambda ys: [2 if y > 0 else 0 for y in ys],
            include_splits=("train",),
        ),
    ]
    checkpoint_path = tmp_path / "shared-scan-checkpoint.pkl"
    parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=requests,
        progress_interval_days=30,
        checkpoint_path=checkpoint_path,
    )

    assert bool(stats_by_trader["stable"].get("success", True)) is True
    assert bool(stats_by_trader["trend"].get("success", True)) is True
    stable_parts = _mapping_or_empty(parts_by_trader.get("stable"))
    trend_parts = _mapping_or_empty(parts_by_trader.get("trend"))
    stable_parts_x = _mapping_or_empty(stable_parts.get("parts_X"))
    trend_parts_x = _mapping_or_empty(trend_parts.get("parts_X"))
    assert len(_sequence_or_empty(stable_parts_x.get("train"))) >= 1
    assert len(_sequence_or_empty(trend_parts_x.get("train"))) >= 1
    assert np.asarray(_sequence_or_empty(stable_parts_x.get("train"))[0]).shape[1] == len(feature_cols)
    assert np.asarray(_sequence_or_empty(trend_parts_x.get("train"))[0]).shape[1] == len(feature_cols[:-2])
    assert stats_by_trader["stable"]["market_env_daily_facts_binding"] == {
        "status": "ready",
        "model_version_id": "mv_test",
    }
    assert stats_by_trader["trend"]["market_env_daily_facts_binding"] == {
        "status": "ready",
        "model_version_id": "mv_test",
    }
    stable_market_env_values = np.concatenate(
        [
            np.asarray(part)[:, feature_cols.index("market_env_probability_top1")]
            for part in _sequence_or_empty(stable_parts_x.get("train"))
        ]
    )
    assert np.isfinite(stable_market_env_values).all()
    assert np.unique(stable_market_env_values).size > 1
    assert _FixtureFinaProvider.init_count == 1
    assert _FakeSectorFeatureProvider.init_count == 1
    assert _FakeSectorFeatureProvider.summary_count == 1
    assert _FakeStockBehaviorProvider.init_count == 1
    assert market_env_calls["count"] == 1
    stable_roe = np.concatenate(
        [
            np.asarray(part)[:, feature_cols.index("roe")]
            for part in _sequence_or_empty(stable_parts_x.get("train"))
        ]
    )
    assert np.allclose(stable_roe, 0.1)
    source_identity = stats_by_trader["stable"]["fina_indicator_pit_source_identity"]
    assert source_identity["status"] == "available"
    assert source_identity["files"][0]["sha256"] == sha256(quarterly_path.read_bytes()).hexdigest()
    checkpoint = ds._read_shared_scan_checkpoint(checkpoint_path)
    assert checkpoint is not None
    assert checkpoint["identity"]["fina_indicator_pit_source_identity"] == source_identity

    ds.build_ssot_ranker_datasets_shared_scan(requests=requests, progress_interval_days=30, checkpoint_path=checkpoint_path)
    checkpoint_bytes = checkpoint_path.read_bytes()
    quarterly.loc[0, "roe"] = 0.9
    _write_csv(quarterly_path, quarterly)
    with pytest.raises(ValueError, match="shared_dataset_checkpoint_identity_mismatch"):
        ds.build_ssot_ranker_datasets_shared_scan(
            requests=requests,
            progress_interval_days=30,
            checkpoint_path=checkpoint_path,
        )
    assert checkpoint_path.read_bytes() == checkpoint_bytes


def test_iter_ssot_cross_section_ranker_groups_v6_keeps_stock_behavior_features(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})
    fake_stock_behavior_provider, market_env_calls = _install_v6_aux_dependencies(monkeypatch, symbols=symbols)

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v6_sector_top3",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "industry_code",
            "margin_balance_ratio",
            "roe",
            "ma_spread_5_20",
            "sector_pct_change",
            "sector_heat_strength",
            "market_env_confidence",
            "amplitude_mean_20d",
            "limit_up_like_freq_60d",
            "crash_tail_ratio_20d",
        ),
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    it, stats = ds.iter_ssot_cross_section_ranker_groups(
        cfg=cfg,
        encode_relevance=lambda ys: [0 for _ in ys],
        include_splits=("train",),
        max_groups=1,
    )
    first = next(iter(it))
    assert bool(stats.get("success", True)) is True
    assert isinstance(first["X"], np.ndarray)
    for feature_name in ("amplitude_mean_20d", "limit_up_like_freq_60d", "crash_tail_ratio_20d"):
        idx = cfg.feature_cols.index(feature_name)
        assert np.isfinite(first["X"][:, idx]).all()
    assert fake_stock_behavior_provider.init_count == 1
    assert market_env_calls["count"] == 1


def test_dataset_support_context_keeps_stock_behavior_when_udm_setup_fails(monkeypatch) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers as helpers

    class _FakeStockBehaviorProvider:
        pass

    def _raise_udm_setup_error() -> object:
        raise RuntimeError("composition root is unavailable")

    monkeypatch.setattr(
        "zinfra.persistence.unified_data_manager.get_local_unified_data_manager",
        _raise_udm_setup_error,
    )
    monkeypatch.setattr(
        "zservices.providers.stock_behavior_provider.StockBehaviorProvider",
        _FakeStockBehaviorProvider,
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "ready", "model_version_id": "market-env-v1"},
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        lambda **_kwargs: (
            pd.DataFrame([{"trade_date": "2026-01-02", "market_env_probability_top1": 0.8}]),
            {"status": "ready", "model_version_id": "market-env-v1"},
        ),
    )

    context = helpers._load_dataset_support_context(
        start_yyyymmdd="20260102",
        end_yyyymmdd="20260102",
        want_v4=False,
        want_v5=False,
        want_v6=False,
        want_v7=False,
        want_v8=False,
        want_v9=False,
        want_v10_1=False,
        want_v10_2a=False,
        want_v10_2b=False,
        want_v11=False,
        want_v11_1=True,
        load_row_maps=False,
    )

    assert isinstance(context["stock_behavior_provider"], _FakeStockBehaviorProvider)
    assert context["sector_provider"] is None
    assert len(context["market_env_frame"]) == 1
    assert context["market_env_daily_facts_binding"] == {
        "status": "ready",
        "model_version_id": "market-env-v1",
    }


def test_dataset_support_context_uses_explicit_bound_market_env_without_active_pointer(monkeypatch) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers as helpers

    captured: dict[str, object] = {}

    def _unexpected_active_resolve() -> object:
        raise AssertionError("active MarketEnv must not be used for a manifest-bound replay")

    def _load_bound(**kwargs):
        captured.update(kwargs)
        frame = pd.DataFrame(
            [{"trade_date": "2026-01-02", "market_env_probability_top1": 0.7}]
        )
        frame["trade_date"] = pd.to_datetime(frame["trade_date"])
        return frame.set_index("trade_date"), {
            "status": "ready",
            "model_version_id": str(kwargs["model_version_id"]),
        }

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        _unexpected_active_resolve,
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_bound_market_env_daily_facts_frame",
        _load_bound,
    )

    context = helpers._load_dataset_support_context(
        start_yyyymmdd="20260102",
        end_yyyymmdd="20260102",
        want_v4=False,
        want_v5=False,
        want_v6=False,
        want_v7=False,
        want_v8=False,
        want_v9=False,
        want_v10_1=False,
        want_v10_2a=False,
        want_v10_2b=False,
        want_v11=False,
        want_v11_1=True,
        load_row_maps=True,
        market_env_model_version_id="market-env-frozen-v1",
    )

    assert captured["model_version_id"] == "market-env-frozen-v1"
    assert captured["required_start_date"] == "2026-01-02"
    assert captured["required_end_date"] == "2026-01-02"
    assert context["market_env_daily_facts_binding"] == {
        "status": "ready",
        "model_version_id": "market-env-frozen-v1",
    }
    assert "2026-01-02" in context["market_env_row_by_date"]


def test_daily_aux_keeps_stock_behavior_when_sector_warmup_fails(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service_scan_helpers as helpers

    class _FailingSectorProvider:
        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date
            raise RuntimeError("sector facts unavailable")

    class _FakeStockBehaviorProvider:
        def _load_day(self, trade_date: str) -> pd.DataFrame:
            return pd.DataFrame(
                [{"symbol": "000001.SZ", "amplitude_mean_20d": 0.12, "trade_date": trade_date}]
            )

    monkeypatch.setattr(helpers, "load_suspend_snapshot", lambda _day: set())
    monkeypatch.setattr(helpers, "load_stk_limit_snapshot", lambda _day: {})
    monkeypatch.setattr(
        helpers,
        "filter_universe_tradable_as_of_snapshot",
        lambda **_kwargs: (["000001.SZ"], {}),
    )

    context = helpers._load_daily_auxiliary_context(
        df_day=pd.DataFrame([{"symbol": "000001.SZ", "open": 10.0}]),
        as_of_date="2026-01-02",
        as_of_yyyymmdd="20260102",
        want_v3=False,
        want_v4=False,
        want_v5=False,
        want_v6=True,
        want_v7=False,
        want_v8=False,
        want_v9=False,
        want_v10_1=False,
        want_v10_2a=False,
        want_v10_2b=False,
        want_v11=False,
        want_v11_1=False,
        fundamental_dir=tmp_path,
        margin_dir=tmp_path,
        fund_flow_dir=tmp_path,
        fina_provider=None,
        sector_provider=_FailingSectorProvider(),
        stock_behavior_provider=_FakeStockBehaviorProvider(),
        sector_summary_frame=pd.DataFrame(),
    )

    assert context["stock_behavior_map"]["000001.SZ"]["amplitude_mean_20d"] == 0.12


def test_build_ssot_ranker_datasets_shared_scan_v6_keeps_stock_behavior_features(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})
    fake_stock_behavior_provider, market_env_calls = _install_v6_aux_dependencies(monkeypatch, symbols=symbols)

    feature_cols = (
        "avg_amount_60d",
        "avg_volume_60d",
        "volatility_20d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "atr_20d",
        "pe_ttm",
        "pb",
        "industry_code",
        "margin_balance_ratio",
        "roe",
        "ma_spread_5_20",
        "sector_pct_change",
        "sector_heat_strength",
        "market_env_confidence",
        "amplitude_mean_20d",
        "limit_up_like_freq_60d",
        "crash_tail_ratio_20d",
    )
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v6_sector_top3",
        feature_cols=feature_cols,
        horizon_days=12,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="stable",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
                include_splits=("train",),
            )
        ],
        progress_interval_days=30,
    )

    assert bool(stats_by_trader["stable"].get("success", True)) is True
    stable_parts = _mapping_or_empty(parts_by_trader.get("stable"))
    parts_x = _mapping_or_empty(stable_parts.get("parts_X"))
    train_parts = _sequence_or_empty(parts_x.get("train"))
    assert train_parts
    first_part = train_parts[0]
    assert isinstance(first_part, np.ndarray)
    for feature_name in ("amplitude_mean_20d", "limit_up_like_freq_60d", "crash_tail_ratio_20d"):
        idx = feature_cols.index(feature_name)
        assert np.isfinite(first_part[:, idx]).all()
    assert fake_stock_behavior_provider.init_count == 1
    assert market_env_calls["count"] == 1


def test_build_ssot_ranker_datasets_shared_scan_v10_1_loads_stock_behavior_features(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})
    fake_stock_behavior_provider, market_env_calls = _install_v6_aux_dependencies(monkeypatch, symbols=symbols)

    feature_cols = (
        "avg_amount_60d",
        "avg_volume_60d",
        "volatility_20d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "atr_20d",
        "pe_ttm",
        "pb",
        "industry_code",
        "margin_balance_ratio",
        "roe",
        "ma_spread_5_20",
        "sector_heat_strength",
        "market_env_probability_top1",
        "amplitude_mean_20d",
        "limit_up_like_freq_60d",
        "crash_tail_ratio_20d",
        "relative_strength_20d",
        "volume_ratio_10d",
        "structure_pullback_quality",
        "structure_distribution_risk_score",
    )
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v10_1_market_heat_plus_structure_candidate",
        feature_cols=feature_cols,
        horizon_days=12,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="stable",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
                include_splits=("train",),
            )
        ],
        progress_interval_days=30,
    )

    assert bool(stats_by_trader["stable"].get("success", True)) is True
    stable_parts = _mapping_or_empty(parts_by_trader.get("stable"))
    parts_x = _mapping_or_empty(stable_parts.get("parts_X"))
    train_parts = _sequence_or_empty(parts_x.get("train"))
    assert train_parts
    first_part = train_parts[0]
    assert isinstance(first_part, np.ndarray)
    for feature_name in (
        "amplitude_mean_20d",
        "limit_up_like_freq_60d",
        "crash_tail_ratio_20d",
        "relative_strength_20d",
        "volume_ratio_10d",
    ):
        idx = feature_cols.index(feature_name)
        assert np.isfinite(first_part[:, idx]).all()
    assert fake_stock_behavior_provider.init_count == 1
    assert market_env_calls["count"] == 1


def test_build_ssot_ranker_datasets_shared_scan_records_profile_and_prefers_sector_batch_lookup(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    class _FakeStockBehaviorProvider:
        def _load_day(self, trade_date: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.1,
                        "gap_up_freq_20d": 0.1,
                        "limit_up_like_freq_60d": 0.1,
                        "long_upper_shadow_freq_20d": 0.1,
                        "long_lower_shadow_freq_20d": 0.1,
                        "turnover_spike_freq_20d": 0.1,
                        "return_skew_20d": 0.1,
                        "crash_tail_ratio_20d": 0.1,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        industry_flow_balance_ratio = 0.04
        industry_net_amount_per_company = 0.05
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.06
        concept_flow_balance_ratio = 0.07
        concept_net_amount_per_company = 0.08

    class _FakeSectorFeatureProvider:
        feature_count = 0
        batch_count = 0

        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = member_date
            idx = pd.date_range(start=pd.Timestamp(start_date), end=pd.Timestamp(end_date), freq="D")
            return pd.DataFrame(
                {
                    "sector_heat_strength": [0.3] * len(idx),
                    "sector_heat_persistence": [0.2] * len(idx),
                    "sector_breadth_ratio": [0.6] * len(idx),
                    "sector_concentration_hhi": [0.1] * len(idx),
                    "industry_moneyflow_strength": [0.2] * len(idx),
                    "concept_moneyflow_strength": [0.2] * len(idx),
                },
                index=idx.normalize(),
            )

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            type(self).feature_count += 1
            return _FakeSectorFeature()

        def get_stock_sector_features_map(self, *, con_codes: list[str], trade_date: str):  # noqa: ANN001
            _ = trade_date
            type(self).batch_count += 1
            return {str(code): _FakeSectorFeature() for code in list(con_codes or [])}

    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", _FakeSectorFeatureProvider)
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())

    market_env_calls = {"count": 0}

    def _fake_resolve_active_market_env_model_context() -> dict[str, str]:
        return {"status": "ready", "model_version_id": "market_env_demo"}

    def _fake_load_market_env_daily_facts_frame(**kwargs) -> tuple[pd.DataFrame, dict]:  # noqa: ANN003
        _ = kwargs
        market_env_calls["count"] += 1
        idx = pd.date_range(start=pd.Timestamp(ymds[0]), end=pd.Timestamp(ymds[-1]), freq="D")
        return pd.DataFrame({"market_env_confidence": [0.8] * len(idx)}, index=idx.normalize()), {}

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        _fake_resolve_active_market_env_model_context,
    )
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_market_env_daily_facts_frame",
        _fake_load_market_env_daily_facts_frame,
    )

    feature_cols = (
        "avg_amount_60d",
        "avg_volume_60d",
        "volatility_20d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "atr_20d",
        "pe_ttm",
        "pb",
        "industry_code",
        "margin_balance_ratio",
        "roe",
        "ma_spread_5_20",
        "sector_pct_change",
        "sector_heat_strength",
        "market_env_confidence",
        "amplitude_mean_20d",
    )
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v5",
        feature_cols=feature_cols,
        horizon_days=12,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    _parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="stable",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
                include_splits=("train",),
            )
        ],
        progress_interval_days=30,
    )

    stable_stats = _mapping_or_empty(stats_by_trader.get("stable"))
    profile = _mapping_or_empty(stable_stats.get("shared_dataset_build_profile"))
    hotspot_names = [
        str(_mapping_or_empty(item).get("phase") or "")
        for item in _sequence_or_empty(profile.get("top_hotspots"))
    ]
    assert _FakeSectorFeatureProvider.batch_count > 0
    assert _FakeSectorFeatureProvider.feature_count == 0
    assert market_env_calls["count"] == 1
    assert _float_or_zero(profile.get("total_seconds")) >= 0.0
    assert "daily_snapshot_read" in hotspot_names


def test_build_ssot_ranker_datasets_shared_scan_v8_prefers_sector_batch_lookup(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    fund_flow_dir = tmp_path / "raw" / "stock" / "fund_flow" / "daily"
    for ymd in ymds:
        _write_csv(
            fund_flow_dir / f"fund_flow_{ymd}.csv",
            pd.DataFrame(
                [
                    {
                        "ts_code": sym,
                        "buy_sm_amount": 1.0,
                        "sell_sm_amount": 1.0,
                        "buy_md_amount": 1.0,
                        "sell_md_amount": 1.0,
                        "buy_lg_amount": 2.0,
                        "sell_lg_amount": 1.0,
                        "buy_elg_amount": 2.0,
                        "sell_elg_amount": 1.0,
                    }
                    for sym in symbols
                ]
            ),
        )
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_fund_flow_snapshot_dir", lambda: fund_flow_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})
    monkeypatch.setattr(
        "share.utils.fina_indicator_pit.build_fina_indicator_pit_snapshot",
        lambda as_of_date: pd.DataFrame(
            [
                {
                    "symbol": sym,
                    "roe": 0.1,
                    "gross_margin": 0.2,
                    "debt_to_assets": 0.3,
                    "ocf_to_or": 0.4,
                    "current_ratio": 1.5,
                }
                for sym in symbols
            ]
        ),
    )

    class _FakeStockBehaviorProvider:
        def _load_day(self, trade_date: str) -> pd.DataFrame:
            return pd.DataFrame(
                [
                    {
                        "symbol": sym,
                        "amplitude_mean_20d": 0.1,
                        "gap_up_freq_20d": 0.1,
                        "limit_up_like_freq_60d": 0.1,
                        "long_upper_shadow_freq_20d": 0.1,
                        "long_lower_shadow_freq_20d": 0.1,
                        "turnover_spike_freq_20d": 0.1,
                        "return_skew_20d": 0.1,
                        "crash_tail_ratio_20d": 0.1,
                        "trade_date": trade_date,
                    }
                    for sym in symbols
                ]
            )

    monkeypatch.setattr("zservices.providers.stock_behavior_provider.StockBehaviorProvider", _FakeStockBehaviorProvider)

    class _FakeSectorFeature:
        sector_count = 1
        sector_pct_change = 0.01
        sector_turnover_rate = 0.02
        industry_net_amount = 3.0
        industry_net_amount_rate = 0.03
        industry_flow_balance_ratio = 0.04
        industry_net_amount_per_company = 0.05
        concept_net_amount = 4.0
        concept_net_amount_rate = 0.06
        concept_flow_balance_ratio = 0.07
        concept_net_amount_per_company = 0.08

    class _FakeSectorFeatureProvider:
        feature_count = 0
        batch_count = 0

        def __init__(self, udm) -> None:  # noqa: ANN001
            _ = udm

        def warmup_day(self, trade_date: str) -> None:
            _ = trade_date

        def build_global_sector_summary_feature_frame(self, *, start_date: str, end_date: str, member_date: str | None = None) -> pd.DataFrame:
            _ = member_date
            idx = pd.date_range(start=pd.Timestamp(start_date), end=pd.Timestamp(end_date), freq="D")
            return pd.DataFrame({"sector_heat_strength": [0.3] * len(idx)}, index=idx.normalize())

        def get_stock_sector_features(self, *, con_code: str, trade_date: str):  # noqa: ANN001
            _ = con_code, trade_date
            type(self).feature_count += 1
            return _FakeSectorFeature()

        def get_stock_sector_features_map(self, *, con_codes: list[str], trade_date: str):  # noqa: ANN001
            _ = trade_date
            type(self).batch_count += 1
            return {str(code): _FakeSectorFeature() for code in list(con_codes or [])}

    monkeypatch.setattr("zservices.sector.sector_feature_provider.SectorFeatureProvider", _FakeSectorFeatureProvider)
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: object())
    monkeypatch.setattr("zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context", lambda: {"status": "not_ready"})

    feature_cols = (
        "avg_amount_60d",
        "avg_volume_60d",
        "volatility_20d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "atr_20d",
        "pe_ttm",
        "pb",
        "industry_code",
        "margin_balance_ratio",
        "roe",
        "ma_spread_5_20",
        "sector_pct_change",
        "sector_heat_strength",
        "amplitude_mean_20d",
        "large_order_buy_ratio",
    )
    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v8_large_order_flow_candidate",
        feature_cols=feature_cols,
        horizon_days=12,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    _parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="stable",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
                include_splits=("train",),
            )
        ],
        progress_interval_days=30,
    )

    assert bool(stats_by_trader["stable"].get("success", True)) is True
    assert _FakeSectorFeatureProvider.batch_count > 0
    assert _FakeSectorFeatureProvider.feature_count == 0


def test_build_ssot_ranker_datasets_shared_scan_retries_transient_snapshot_read_failure(monkeypatch, tmp_path) -> None:
    from zservices.training import stock_selection_lgbm_ranker_ssot_dataset_service as ds

    daily_dir, fundamental_dir, margin_dir, basic_dir, _symbols, ymds = _prepare_minimal_ranker_raw_fixture(tmp_path)
    monkeypatch.setattr(ds, "_resolve_stock_daily_daily_snapshot_dir", lambda: daily_dir)
    monkeypatch.setattr(ds, "_resolve_fundamental_daily_snapshot_dir", lambda: fundamental_dir)
    monkeypatch.setattr(ds, "_resolve_margin_daily_snapshot_dir", lambda: margin_dir)
    monkeypatch.setattr(ds, "_resolve_stock_basic_dir", lambda: basic_dir)
    monkeypatch.setattr(ds, "load_suspend_snapshot", lambda _yyyymmdd: set())
    monkeypatch.setattr(ds, "load_stk_limit_snapshot", lambda _yyyymmdd: {})

    original_read_csv = pd.read_csv
    failed_once: set[str] = set()

    def _fake_read_csv(*args, **kwargs):  # noqa: ANN002, ANN003
        path_str = str(args[0])
        if path_str.endswith(f"{ymds[0]}_stock_daily.csv") and path_str not in failed_once:
            failed_once.add(path_str)
            raise ParserError("transient parse failure")
        return original_read_csv(*args, **kwargs)

    monkeypatch.setattr(ds.pd, "read_csv", _fake_read_csv)

    cfg = ds.SSOTRankerDatasetConfig(
        label_family="controlled_offensive_v1",
        feature_set_version="stock_selection_features_v3",
        feature_cols=(
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_5d",
            "return_10d",
            "return_20d",
            "return_60d",
            "atr_20d",
            "pe_ttm",
            "pb",
            "industry_code",
            "margin_balance_ratio",
            "roe",
            "ma_spread_5_20",
        ),
        horizon_days=5,
        train_month_start=202501,
        train_month_end=202503,
        val_month_start=209901,
        val_month_end=209901,
        test_month_start=209902,
        test_month_end=209902,
        start_yyyymmdd=ymds[0],
        end_yyyymmdd=ymds[-1],
        embargo_trading_days=0,
    )

    _parts_by_trader, stats_by_trader = ds.build_ssot_ranker_datasets_shared_scan(
        requests=[
            ds.SharedTraderDatasetRequest(
                trader_type="stable",
                cfg=cfg,
                encode_relevance=lambda ys: [1 if y > 0 else 0 for y in ys],
                include_splits=("train",),
            )
        ],
    )

    stats = stats_by_trader["stable"]
    assert stats["snapshot_read_success_days"] == len(ymds)
    assert stats["snapshot_read_failed_days"] == 0
    assert stats["snapshot_read_failure_samples"] == []
