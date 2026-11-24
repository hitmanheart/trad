from __future__ import annotations

import hashlib
import inspect
import pickle
from contextlib import nullcontext
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from strategies.stock_selector import create_stock_selector


class _DummyRanker:
    def predict(self, X: object) -> np.ndarray:
        # Higher score for earlier rows
        n = int(getattr(X, "shape", [0])[0])
        return np.asarray(list(reversed(range(n))), dtype=float)


class _FixedScoreRanker:
    def __init__(self, scores: list[float]) -> None:
        self._scores = list(scores)

    def predict(self, X: object) -> np.ndarray:
        n = int(getattr(X, "shape", [0])[0])
        return np.asarray(self._scores[:n], dtype=float)


class _StubDataManager:
    def __init__(self, data_by_symbol: dict[str, pd.DataFrame]) -> None:
        self._data = dict(data_by_symbol)

    def get_stock_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return self._data.get(str(symbol), pd.DataFrame())


def test_lgbm_ranker_diagnostics_read_nested_training_parameter_snapshot() -> None:
    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    _, diagnostics = score_candidates_with_lgbm_ranker(
        data_manager=object(),
        candidates=[],
        as_of_date="2026-08-04",
        payload={
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "training_parameter_snapshot": {
                "train_window_months": 6,
                "sample_time_decay_enabled": True,
                "market_state_weight_enabled": True,
            },
        },
    )

    assert diagnostics["train_window_months"] == 6
    assert diagnostics["sample_time_decay_enabled"] is True
    assert diagnostics["market_state_weight_enabled"] is True


def test_lgbm_ranker_diagnostics_do_not_report_missing_parameters_as_disabled() -> None:
    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    _, diagnostics = score_candidates_with_lgbm_ranker(
        data_manager=object(),
        candidates=[],
        as_of_date="2026-08-04",
        payload={
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        },
    )

    assert diagnostics["train_window_months"] is None
    assert diagnostics["sample_time_decay_enabled"] is None
    assert diagnostics["market_state_weight_enabled"] is None


def _adjusted_price_test_frame(dates: pd.DatetimeIndex, *, base_price: float) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "open": base_price + np.linspace(0.0, 1.0, len(dates)),
            "high": base_price + 1.5 + np.linspace(0.0, 1.0, len(dates)),
            "low": base_price - 1.0 + np.linspace(0.0, 1.0, len(dates)),
            "close": base_price + np.linspace(0.0, 1.0, len(dates)),
            "volume": np.full(len(dates), 1000.0),
            "amount": np.full(len(dates), base_price * 1000.0),
        },
        index=dates,
    )


def _write_adjusted_factor_days(
    *,
    root: Path,
    dates: pd.DatetimeIndex,
    symbols: tuple[str, ...],
    missing: tuple[str, pd.Timestamp] | None = None,
) -> None:
    factor_dir = root / "trad_data" / "unified" / "raw" / "stock" / "adj_factor" / "daily"
    factor_dir.mkdir(parents=True, exist_ok=True)
    for date in dates:
        rows = [
            {
                "symbol": symbol,
                "date": pd.Timestamp(date).strftime("%Y%m%d"),
                "adj_factor": 1.0,
            }
            for symbol in symbols
            if missing is None
            or symbol != missing[0]
            or pd.Timestamp(date).normalize() != pd.Timestamp(missing[1]).normalize()
        ]
        pd.DataFrame(rows, columns=["symbol", "date", "adj_factor"]).to_csv(
            factor_dir / f"{pd.Timestamp(date).strftime('%Y%m%d')}_adj_factor.csv",
            index=False,
        )


def test_adjusted_price_serving_fails_closed_for_any_candidate_factor_gap(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    dates = pd.bdate_range(end="2026-01-26", periods=61)
    _write_adjusted_factor_days(
        root=tmp_path,
        dates=dates,
        symbols=("AAA", "BBB"),
        missing=("BBB", pd.Timestamp(dates[10])),
    )
    dm = _StubDataManager(
        {
            "AAA": _adjusted_price_test_frame(dates, base_price=10.0),
            "BBB": _adjusted_price_test_frame(dates, base_price=20.0),
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diagnostics = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "BBB"],
        as_of_date="2026-01-26",
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["relative_strength_20d"],
            "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
            "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
            "price_input_identity": {"identity_scope": "daily_snapshot_range_count_metadata_sha256_v1"},
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )

    assert scored == []
    assert diagnostics["status"] == "error"
    assert diagnostics["reason"] == "adjusted_price_data_not_ready"
    failure = diagnostics["adjusted_price_data_not_ready"]
    assert isinstance(failure, dict)
    assert failure["failed_candidate_count"] == 1
    assert failure["failure_samples"][0]["symbol"] == "BBB"
    assert failure["failure_samples"][0]["reason"] == "missing_adj_factor_trade_dates"


def test_adjusted_price_serving_loads_factor_dates_from_actual_symbol_history(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    market_dates = pd.bdate_range(end="2026-01-26", periods=121)
    symbol_dates = market_dates[::2]
    stock_daily_dir = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "daily"
    stock_daily_dir.mkdir(parents=True, exist_ok=True)
    for date in market_dates:
        ymd = pd.Timestamp(date).strftime("%Y%m%d")
        pd.DataFrame([{"symbol": "MARKET", "date": ymd}]).to_csv(
            stock_daily_dir / f"{ymd}_stock_daily.csv",
            index=False,
        )
    _write_adjusted_factor_days(
        root=tmp_path,
        dates=symbol_dates,
        symbols=("AAA",),
    )
    dm = _StubDataManager({"AAA": _adjusted_price_test_frame(symbol_dates, base_price=10.0)})

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diagnostics = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date="2026-01-26",
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["relative_strength_20d"],
            "feature_set_version": "stock_selection_features_v12_adjusted_price_dual_view_candidate",
            "price_adjustment_semantics": "raw_ohlc_times_same_day_adj_factor_v1",
            "price_input_identity": {"identity_scope": "daily_snapshot_range_count_metadata_sha256_v1"},
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )

    assert diagnostics["status"] == "success"
    assert [symbol for symbol, _score in scored] == ["AAA"]


def test_lgbm_ranker_path_scores_and_orders_symbols(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")

    def _mk_df(base: float) -> pd.DataFrame:
        df = pd.DataFrame(
            {
                "open": base + np.linspace(0, 1, len(dates)),
                "high": base + 1.0,
                "low": base - 1.0,
                "close": base + np.linspace(0, 1, len(dates)),
                "volume": np.full(len(dates), 1000.0),
            },
            index=dates,
        )
        return df

    dm = _StubDataManager({"AAA": _mk_df(10.0), "BBB": _mk_df(20.0), "CCC": _mk_df(30.0)})

    # Write dummy model payload
    model_path = Path("model.pkl")
    payload = {
        "model": _DummyRanker(),
        "feature_cols": [
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_20d",
            "return_5d",
        ],
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "trained_at": datetime.now().isoformat(),
        "label_version": "label_v2_open_open_h5",
        "style_fit_formal_blend_weight": 0.0,
    }
    model_path.write_bytes(pickle.dumps(payload))

    selector = create_stock_selector(
        {
            "supervised_enabled": False,
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_path": str(model_path),
        },
        data_manager=dm,
        market_judge=None,
    )
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date(as_of)

    # market_snapshot is a minimal snapshot (index=symbol) used only for candidate screening.
    snap = pd.DataFrame(
        [
            {"symbol": "AAA", "open": 10.0, "close": 10.0, "volume": 100.0},
            {"symbol": "BBB", "open": 20.0, "close": 20.0, "volume": 100.0},
            {"symbol": "CCC", "open": 30.0, "close": 30.0, "volume": 100.0},
        ]
    ).set_index("symbol")

    out = selector.select_stocks(snap, trader_type="stable")
    assert out == ["AAA", "BBB", "CCC"]

    last = selector.get_last_selection_payload() or {}
    assert str(last.get("used_moe")) == "False"
    assert last.get("selections") == ["AAA", "BBB", "CCC"]
    assert isinstance(last.get("scores"), list)


def test_lgbm_ranker_v3_loads_ssot_snapshots_best_effort(tmp_path, monkeypatch) -> None:
    """v3 特征需要额外 SSOT 快照；该测试验证不会因为缺/有快照而崩溃。"""
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    as_of_ymd = "20260126"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")

    def _mk_df(base: float) -> pd.DataFrame:
        df = pd.DataFrame(
            {
                "open": base + np.linspace(0, 1, len(dates)),
                "high": base + 1.0,
                "low": base - 1.0,
                "close": base + np.linspace(0, 1, len(dates)),
                "volume": np.full(len(dates), 1000.0),
            },
            index=dates,
        )
        return df

    dm = _StubDataManager({"AAA": _mk_df(10.0), "BBB": _mk_df(20.0), "CCC": _mk_df(30.0)})

    # Minimal SSOT snapshots needed by v3 (best-effort paths; symbols are arbitrary in this unit test).
    root = Path("trad_data") / "unified" / "raw" / "stock"
    (root / "fundamental" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "margin" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "basic").mkdir(parents=True, exist_ok=True)
    (root / "stock_daily" / "daily").mkdir(parents=True, exist_ok=True)

    pd.DataFrame(
        [
            {"ts_code": "AAA", "industry": "银行"},
            {"ts_code": "BBB", "industry": "银行"},
            {"ts_code": "CCC", "industry": "银行"},
        ]
    ).to_csv(root / "basic" / f"stock_basic_{as_of_ymd}.csv", index=False)

    pd.DataFrame(
        [
            {"ts_code": "AAA", "pe_ttm": 10.0, "pb": 1.2, "ps_ttm": 2.3, "dv_ttm": 0.5, "total_mv": 1000.0, "circ_mv": 100.0, "turnover_rate_f": 3.0},
            {"ts_code": "BBB", "pe_ttm": 11.0, "pb": 1.3, "ps_ttm": 2.4, "dv_ttm": 0.6, "total_mv": 1100.0, "circ_mv": 110.0, "turnover_rate_f": 3.1},
            {"ts_code": "CCC", "pe_ttm": 12.0, "pb": 1.4, "ps_ttm": 2.5, "dv_ttm": 0.7, "total_mv": 1200.0, "circ_mv": 120.0, "turnover_rate_f": 3.2},
        ]
    ).to_csv(root / "fundamental" / "daily" / f"{as_of_ymd}_fundamental.csv", index=False)

    # Create 6 trading-day markers for margin_buy history and margin snapshots.
    hist_days = ["20260119", "20260120", "20260121", "20260122", "20260123", "20260126"]
    for i, ymd in enumerate(hist_days):
        pd.DataFrame([{"trade_date": int(ymd), "symbol": "AAA", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "amount": 1}]).to_csv(
            root / "stock_daily" / "daily" / f"{ymd}_stock_daily.csv",
            index=False,
        )
        margin_path = root / "margin" / "daily" / f"{ymd}_margin.csv"
        if i == 0:
            continue
        if i == 1:
            margin_path.write_bytes(b"")
            continue
        if i == 2:
            margin_path.write_bytes(b"unexpected_header\ninvalid\n")
            continue
        pd.DataFrame(
            [
                {"symbol": "AAA", "margin_balance": 10.0, "margin_buy": 100.0 + i},
                {"symbol": "BBB", "margin_balance": 10.0, "margin_buy": 100.0 + i},
                {"symbol": "CCC", "margin_balance": 10.0, "margin_buy": 100.0 + i},
            ]
        ).to_csv(margin_path, index=False)

    # Write dummy model payload with v3 metadata
    model_path = Path("model_v3.pkl")
    payload = {
        "model": _DummyRanker(),
        "feature_cols": [
            "avg_amount_60d",
            "avg_volume_60d",
            "volatility_20d",
            "return_20d",
            "pe_ttm",
            "industry_code",
            "margin_balance_ratio",
        ],
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "industry_code_map": {"银行": 0},
        "trained_at": datetime.now().isoformat(),
        "label_version": "label_v2_open_open_h5",
        "style_fit_formal_blend_weight": 0.0,
    }
    model_path.write_bytes(pickle.dumps(payload))

    selector = create_stock_selector(
        {
            "supervised_enabled": False,
            "lgbm_ranker_enabled": True,
            "lgbm_ranker_model_path": str(model_path),
        },
        data_manager=dm,
        market_judge=None,
    )
    selector.set_stock_pool(["AAA", "BBB", "CCC"])
    selector.set_as_of_date(as_of)

    snap = pd.DataFrame(
        [
            {"symbol": "AAA", "open": 10.0, "close": 10.0, "volume": 100.0},
            {"symbol": "BBB", "open": 20.0, "close": 20.0, "volume": 100.0},
            {"symbol": "CCC", "open": 30.0, "close": 30.0, "volume": 100.0},
        ]
    ).set_index("symbol")

    out = selector.select_stocks(snap, trader_type="stable")
    assert out == ["AAA", "BBB", "CCC"]
    result = selector.get_last_selection_payload()
    assert result is not None
    diagnostics = result["diagnostics"]
    assert isinstance(diagnostics, dict)
    reads = diagnostics["margin_input_reads"]
    assert {
        row["file_trade_date"]: row["status"]
        for row in reads
        if row["purpose"] == "buy_history"
    } == dict(zip(hist_days, ["missing", "empty", "invalid_csv", "read", "read", "read"], strict=True))
    balance = next(row for row in reads if row["purpose"] == "balance")
    current = root / "margin" / "daily" / f"{as_of_ymd}_margin.csv"
    assert balance["file_trade_date"] == as_of_ymd
    assert balance["sha256"] == hashlib.sha256(current.read_bytes()).hexdigest()
    assert datetime.fromisoformat(balance["read_at_utc"]).utcoffset().total_seconds() == 0


def test_lgbm_ranker_v3_train_predict_smoke(tmp_path, monkeypatch) -> None:
    """A-T2（最小闭环）：训练一个小 LGBMRanker(v3 schema) -> 用 v3 推理侧评分不报错。"""
    try:
        from lightgbm.sklearn import LGBMRanker
    except ImportError:
        # lightgbm 在某些最小环境下可能不可用；该测试作为 smoke，不应阻断其余单测。
        return

    monkeypatch.chdir(tmp_path)

    feature_cols = [
        "atr_20d",
        "avg_amount_60d",
        "avg_volume_60d",
        "return_5d",
        "return_10d",
        "return_20d",
        "return_60d",
        "volatility_20d",
        "pe_ttm",
        "pb",
        "ps_ttm",
        "dv_ttm",
        "turnover_rate_f",
        "total_mv_log",
        "circ_mv_log",
        "industry_code",
        "margin_balance_ratio",
        "margin_buy_chg_5d",
    ]
    rng = np.random.default_rng(0)
    X_train = rng.normal(size=(6, len(feature_cols))).astype(float)
    y_train = np.asarray([0, 1, 2, 3, 4, 0], dtype=int)
    g_train = [3, 3]

    model = LGBMRanker(
        n_estimators=10,
        learning_rate=0.1,
        random_state=0,
        n_jobs=1,
    )
    model.fit(X_train, y_train, group=g_train)

    # Prepare SSOT snapshots for v3 inference
    as_of = "2026-01-26"
    as_of_ymd = "20260126"
    root = Path("trad_data") / "unified" / "raw" / "stock"
    (root / "fundamental" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "margin" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "basic").mkdir(parents=True, exist_ok=True)
    (root / "stock_daily" / "daily").mkdir(parents=True, exist_ok=True)

    pd.DataFrame([{"ts_code": "AAA", "industry": "银行"}]).to_csv(root / "basic" / f"stock_basic_{as_of_ymd}.csv", index=False)
    pd.DataFrame(
        [{"ts_code": "AAA", "pe_ttm": 10.0, "pb": 1.2, "ps_ttm": 2.3, "dv_ttm": 0.5, "total_mv": 1000.0, "circ_mv": 100.0, "turnover_rate_f": 3.0}]
    ).to_csv(root / "fundamental" / "daily" / f"{as_of_ymd}_fundamental.csv", index=False)
    hist_days = ["20260119", "20260120", "20260121", "20260122", "20260123", "20260126"]
    for i, ymd in enumerate(hist_days):
        pd.DataFrame([{"trade_date": int(ymd), "symbol": "AAA", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "amount": 1}]).to_csv(
            root / "stock_daily" / "daily" / f"{ymd}_stock_daily.csv",
            index=False,
        )
        pd.DataFrame([{"symbol": "AAA", "margin_balance": 10.0, "margin_buy": 100.0 + i}]).to_csv(root / "margin" / "daily" / f"{ymd}_margin.csv", index=False)

    # Data manager returns enough OHLCV history to build v2/v3 base features
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0,
                    "low": 9.0,
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    payload = {
        "model": model,
        "feature_cols": feature_cols,
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "industry_code_map": {"银行": 0},
        "label_version": "label_v2_open_open_h5",
        "style_fit_formal_blend_weight": 0.0,
    }
    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload=payload,
    )
    assert diag.get("status") == "success"
    assert len(scored) == 1


def test_lgbm_ranker_v5_uses_stock_behavior_and_market_env(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    as_of_ymd = "20260126"
    root = Path("trad_data") / "unified"
    (root / "raw" / "stock" / "fundamental" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "margin" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "basic").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "stock_daily" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "derived" / "stock_behavior" / "daily").mkdir(parents=True, exist_ok=True)

    pd.DataFrame([{"ts_code": "AAA", "industry": "银行"}]).to_csv(
        root / "raw" / "stock" / "basic" / f"stock_basic_{as_of_ymd}.csv",
        index=False,
    )
    pd.DataFrame(
        [{"ts_code": "AAA", "pe_ttm": 10.0, "pb": 1.2, "ps_ttm": 2.3, "dv_ttm": 0.5, "total_mv": 1000.0, "circ_mv": 100.0, "turnover_rate_f": 3.0}]
    ).to_csv(root / "raw" / "stock" / "fundamental" / "daily" / f"{as_of_ymd}_fundamental.csv", index=False)
    hist_days = ["20260119", "20260120", "20260121", "20260122", "20260123", "20260126"]
    for i, ymd in enumerate(hist_days):
        pd.DataFrame([{"trade_date": int(ymd), "symbol": "AAA", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "amount": 1}]).to_csv(
            root / "raw" / "stock" / "stock_daily" / "daily" / f"{ymd}_stock_daily.csv",
            index=False,
        )
        pd.DataFrame([{"symbol": "AAA", "margin_balance": 10.0, "margin_buy": 100.0 + i}]).to_csv(
            root / "raw" / "stock" / "margin" / "daily" / f"{ymd}_margin.csv",
            index=False,
        )
    pd.DataFrame(
        [
            {
                "trade_date": as_of,
                "symbol": "AAA",
                "feature_version": "stock_behavior_features_v1",
                "amplitude_mean_20d": 0.03,
                "gap_up_freq_20d": 0.2,
                "limit_up_like_freq_60d": 0.05,
                "long_upper_shadow_freq_20d": 0.1,
                "long_lower_shadow_freq_20d": 0.15,
                "turnover_spike_freq_20d": 0.25,
                "return_skew_20d": 0.3,
                "crash_tail_ratio_20d": 0.05,
                "ready_flag": 1,
                "missing_reason": "",
                "source_window_start": "2025-10-01",
                "source_window_end": as_of,
            }
        ]
    ).to_csv(root / "derived" / "stock_behavior" / "daily" / f"{as_of_ymd}_stock_behavior.csv", index=False)

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_active_market_env_daily_fact",
        lambda **kwargs: (
            {
                "market_env_probability_distribution_json": (
                    '{"high_volatility":0.05,"low_volatility":0.15,'
                    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
                ),
                "market_env_confidence": 0.8,
                "market_trend_direction": "upward",
                "market_trend_strength": 0.6,
                "market_volatility_state": "low",
            },
            {"status": "ready"},
        ),
    )

    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    payload = {
        "model": _DummyRanker(),
        "feature_cols": [
            "avg_amount_60d",
            "return_20d",
            "market_env_prob_trend_up",
            "amplitude_mean_20d",
            "crash_tail_ratio_20d",
        ],
        "design_version": "stock_selection_lgbm_fix_lgbm_2_v1",
        "training_profile_id": "stock_selection_lgbm_profile_18m_td84_msw_soft_v1",
        "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
        "industry_code_map": {"银行": 0},
        "label_version": "label_v2_open_open_h5",
        "style_fit_formal_blend_weight": 0.0,
    }
    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload=payload,
        trader_type="stable",
    )
    assert diag.get("status") == "success"
    assert diag.get("design_version") == "stock_selection_lgbm_fix_lgbm_2_v1"
    assert diag.get("training_profile_id") == "stock_selection_lgbm_profile_18m_td84_msw_soft_v1"
    assert len(scored) == 1
    assert diag.get("top_candidate_diagnostics")


def test_lgbm_ranker_does_not_select_unbound_model_by_directory_mtime(tmp_path: Path) -> None:
    from strategies.stock_selector_lgbm_ranker import resolve_lgbm_ranker_model_path

    model_dir = tmp_path / "models"
    model_dir.mkdir()
    (model_dir / "trend__unadopted.pkl").write_bytes(b"candidate")

    assert resolve_lgbm_ranker_model_path(
        config={"lgbm_ranker_model_dir": str(model_dir)},
        trader_type="trend",
    ) is None
    assert resolve_lgbm_ranker_model_path(
        config={
            "lgbm_ranker_model_paths": {"trend": str(tmp_path / "missing.pkl")},
            "lgbm_ranker_model_dir": str(model_dir),
        },
        trader_type="trend",
    ) is None


def test_lgbm_ranker_explicit_model_path_failure_is_fail_closed(tmp_path: Path) -> None:
    from strategies.stock_selector_lgbm_ranker import resolve_lgbm_ranker_model_path

    model_dir = tmp_path / "models"
    model_dir.mkdir()
    (model_dir / "stable__unadopted.pkl").write_bytes(b"candidate")

    assert resolve_lgbm_ranker_model_path(
        config={
            "lgbm_ranker_model_path": str(tmp_path / "missing.pkl"),
            "lgbm_ranker_model_dir": str(model_dir),
        },
        trader_type="stable",
    ) is None


def test_lgbm_ranker_payload_and_scoring_use_trader_market_env_binding(
    tmp_path, monkeypatch
) -> None:
    monkeypatch.chdir(tmp_path)
    model_path = tmp_path / "bound_model.pkl"
    model_path.write_bytes(
        pickle.dumps(
            {
                "model": _DummyRanker(),
                "feature_cols": ["market_env_prob_trend_up"],
                "feature_set_version": (
                    "stock_selection_features_v11_1_energy_profile_trader_specific"
                ),
                "style_fit_formal_blend_weight": 0.0,
            }
        )
    )

    from strategies.stock_selector_lgbm_ranker import (
        load_lgbm_ranker_payload,
        score_candidates_with_lgbm_ranker,
    )
    from zservices.trading.lgbm_ranker_runtime_adapters import (
        create_zservices_lgbm_ranker_runtime_adapters,
    )

    payload = load_lgbm_ranker_payload(
        config={
            "lgbm_ranker_model_paths": {"trend": str(model_path)},
            "lgbm_ranker_market_env_model_version_ids": {
                "trend": "market_env_bound_v1"
            },
        },
        trader_type="trend",
    )
    assert payload is not None
    assert payload["_market_env_model_version_id_binding"] == "market_env_bound_v1"

    called: dict[str, object] = {}
    adapters = create_zservices_lgbm_ranker_runtime_adapters()

    def _load_bound_market_env(**kwargs):
        called.update(kwargs)
        return (
            {
                "market_env_probability_distribution_json": (
                    '{"trend_up":0.65,"neutral":0.35}'
                ),
                "market_env_confidence": 0.8,
            },
            {"status": "ready"},
        )

    monkeypatch.setattr(
        adapters.market_env_daily_facts,
        "load_active",
        _load_bound_market_env,
    )
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    data_manager = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": np.linspace(10.0, 11.0, len(dates)),
                    "high": np.linspace(11.0, 12.0, len(dates)),
                    "low": np.linspace(9.0, 10.0, len(dates)),
                    "close": np.linspace(10.0, 11.0, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    score_candidates_with_lgbm_ranker(
        data_manager=data_manager,
        candidates=["AAA"],
        as_of_date="2026-01-26",
        payload=payload,
        trader_type="trend",
        runtime_adapters=adapters,
    )

    assert called["model_version_id"] == "market_env_bound_v1"


def test_lgbm_ranker_no_longer_infers_archived_marker_cols_when_version_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["avg_amount_60d", "return_20d", "market_env_prob_trend_up"],
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )

    assert scored == []
    assert diag.get("status") == "error"
    assert diag.get("reason") == "missing_feature_set_version_no_unique_marker_cols"


@pytest.mark.parametrize(
    "feature_set_version",
    [
        "stock_selection_features_v2",
        "stock_selection_features_v3",
        "stock_selection_features_v5",
        "stock_selection_features_v6_sector_top3",
        "stock_selection_features_v7_sector_resonance_candidate",
        "stock_selection_features_v9_structure_intent_candidate",
        "stock_selection_features_v10_1_market_heat_plus_structure_candidate",
        "stock_selection_features_v10_2b_structure_candidate",
        "stock_selection_features_v11_structure_stable_heat",
    ],
)
def test_lgbm_ranker_rejects_archived_serving_feature_sets(
    tmp_path,
    monkeypatch,
    feature_set_version: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date="2026-01-26",
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["avg_amount_60d", "return_20d"],
            "feature_set_version": feature_set_version,
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )
    assert scored == []
    assert diag.get("status") == "error"
    assert diag.get("reason") == f"archived_feature_set_version:{feature_set_version}"


def test_lgbm_ranker_feature_set_registry_versions_have_lifecycle() -> None:
    from share.contracts.model_version_contracts import get_stock_selection_feature_set_lifecycle
    from strategies.stock_selector_lgbm_feature_sets import (
        SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS,
        get_lgbm_ranker_marker_feature_sets,
        get_lgbm_ranker_serving_feature_set_spec,
    )

    marker_sets = get_lgbm_ranker_marker_feature_sets()
    assert marker_sets
    assert all(marker_sets.values())

    versions = set(SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS) | set(marker_sets)
    unknown_versions = [
        version
        for version in sorted(versions)
        if get_stock_selection_feature_set_lifecycle(version).get("lifecycle") == "unknown"
    ]
    assert unknown_versions == []
    assert {
        version
        for version in SUPPORTED_LGBM_RANKER_SERVING_FEATURE_SET_VERSIONS
        if get_lgbm_ranker_serving_feature_set_spec(version) is None
    } == set()


def test_lgbm_ranker_scoring_module_does_not_define_marker_feature_sets() -> None:
    from strategies import stock_selector_lgbm_ranker as ranker

    marker_names = [name for name in vars(ranker) if name.endswith("MARKER_FEATURES")]
    assert marker_names == []


def test_lgbm_ranker_scoring_module_uses_feature_set_spec_for_dispatch() -> None:
    from strategies import stock_selector_lgbm_ranker as ranker

    source = inspect.getsource(ranker)
    assert "feature_set_version in {" not in source
    assert "elif feature_set_version ==" not in source
    assert "get_lgbm_ranker_serving_feature_set_spec" in source


def test_lgbm_ranker_accepts_v11_structure_stable_heat_serving(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload={
            "model": _DummyRanker(),
            "feature_cols": [
                "avg_amount_60d",
                "return_20d",
                "relative_strength_20d",
                "volume_ratio_10d",
                "structure_pullback_quality",
                "structure_distribution_risk_score",
            ],
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "label_version": "label_v7_industry_neutral_quality_guard_v2_h12",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )

    assert diag.get("status") == "success"
    assert diag.get("feature_set_version") == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert diag.get("feature_set_lifecycle") == "formal"
    assert len(scored) == 1


def test_lgbm_ranker_accepts_v11_1_energy_profile_trader_specific_serving(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    as_of_ymd = "20260126"
    root = Path("trad_data") / "unified"
    (root / "raw" / "stock" / "fundamental" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "margin" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "basic").mkdir(parents=True, exist_ok=True)
    (root / "raw" / "stock" / "stock_daily" / "daily").mkdir(parents=True, exist_ok=True)
    (root / "derived" / "stock_behavior" / "daily").mkdir(parents=True, exist_ok=True)

    pd.DataFrame([{"ts_code": "AAA", "industry": "电子"}]).to_csv(
        root / "raw" / "stock" / "basic" / f"stock_basic_{as_of_ymd}.csv",
        index=False,
    )
    pd.DataFrame(
        [{"ts_code": "AAA", "pe_ttm": 10.0, "pb": 1.2, "ps_ttm": 2.3, "dv_ttm": 0.5, "total_mv": 1000.0, "circ_mv": 100.0, "turnover_rate_f": 3.0}]
    ).to_csv(root / "raw" / "stock" / "fundamental" / "daily" / f"{as_of_ymd}_fundamental.csv", index=False)
    for i, ymd in enumerate(["20260119", "20260120", "20260121", "20260122", "20260123", "20260126"]):
        pd.DataFrame([{"trade_date": int(ymd), "symbol": "AAA", "open": 1, "high": 1, "low": 1, "close": 1, "volume": 1, "amount": 1}]).to_csv(
            root / "raw" / "stock" / "stock_daily" / "daily" / f"{ymd}_stock_daily.csv",
            index=False,
        )
        pd.DataFrame([{"symbol": "AAA", "margin_balance": 10.0, "margin_buy": 100.0 + i}]).to_csv(
            root / "raw" / "stock" / "margin" / "daily" / f"{ymd}_margin.csv",
            index=False,
        )
    pd.DataFrame(
        [
            {
                "trade_date": as_of,
                "symbol": "AAA",
                "feature_version": "stock_behavior_features_v2",
                "relative_strength_20d": 0.4,
                "volume_ratio_10d": 1.1,
                "amount_ratio_10v10": 1.6,
                "volume_ratio_10v10": 1.5,
                "energy_confirm_uptrend": 0.8,
                "energy_stall_risk": 0.1,
                "quiet_pullback_quality": 0.7,
                "ready_flag": 1,
                "missing_reason": "",
                "source_window_start": "2025-10-01",
                "source_window_end": as_of,
            }
        ]
    ).to_csv(root / "derived" / "stock_behavior" / "daily" / f"{as_of_ymd}_stock_behavior.csv", index=False)

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_active_market_env_daily_fact",
        lambda **kwargs: (
            {"market_env_probability_distribution_json": '{"trend_up":0.65,"neutral":0.35}', "market_env_confidence": 0.8},
            {"status": "ready"},
        ),
    )

    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["avg_amount_60d", "return_20d", "amount_ratio_10v10", "energy_stall_risk"],
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "industry_code_map": {"电子": 0},
            "label_version": "label_v7_industry_neutral_quality_guard_v2_h5",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="trend",
    )

    assert diag.get("status") == "success"
    assert diag.get("feature_set_version") == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert diag.get("feature_set_lifecycle") == "formal"
    assert len(scored) == 1


@pytest.mark.parametrize("ann_date", ["20260125", "20260127"])
@pytest.mark.parametrize("frozen_quarterly", [False, True])
def test_lgbm_ranker_does_not_consume_future_financial_pit_cache(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    ann_date: str,
    frozen_quarterly: bool,
) -> None:
    from share.utils import fina_indicator_pit
    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    monkeypatch.chdir(tmp_path)

    class _TemporaryPaths:
        def get_data_dir(self, subdir: str | None = None) -> Path:
            return tmp_path / "data" / str(subdir or "")

        def get_cache_dir(self, subdir: str | None = None) -> Path:
            return tmp_path / "cache" / str(subdir or "")

    class _CaptureRanker:
        def __init__(self) -> None:
            self.inputs: list[np.ndarray] = []

        def predict(self, values: np.ndarray) -> np.ndarray:
            self.inputs.append(values.copy())
            return np.zeros(len(values), dtype=float)

    monkeypatch.setattr(fina_indicator_pit, "PathManager", _TemporaryPaths)
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.load_active_market_env_daily_fact",
        lambda **kwargs: ({}, {"status": "unavailable"}),
    )
    cache_path = fina_indicator_pit.get_fina_indicator_pit_path(as_of_date="2026-01-26")
    cache_path.parent.mkdir(parents=True)
    pd.DataFrame(
        [{"symbol": "AAA", "pit_date": "20260126", "ann_date": ann_date, "end_date": "20250930", "roe": 99.0}]
    ).to_csv(cache_path, index=False)
    original_cache = cache_path.read_bytes()
    raw_root = tmp_path / "data" / "raw"
    quarterly_path = raw_root / "stock" / "fina_indicator" / "quarterly" / "20250930_fina_indicator.csv"
    if frozen_quarterly:
        quarterly_path.parent.mkdir(parents=True)
        pd.DataFrame([{
            "symbol": "AAA", "ann_date": ann_date, "end_date": "20250930", "roe": 7.0,
        }]).to_csv(quarterly_path, index=False)
    dates = pd.bdate_range(end="2026-01-26", periods=160)
    model = _CaptureRanker()

    def score() -> tuple[list[tuple[str, float]], dict[str, object]]:
        return score_candidates_with_lgbm_ranker(
            data_manager=_StubDataManager({"AAA": _adjusted_price_test_frame(dates, base_price=10.0)}),
            candidates=["AAA"],
            as_of_date="2026-01-26",
            payload={
                "model": model,
                "feature_cols": ["roe"],
                "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
                "style_fit_formal_blend_weight": 0.0,
            },
            trader_type="stable",
        )

    scope = fina_indicator_pit.freeze_fina_indicator_pit_provider(data_root=raw_root) if frozen_quarterly else nullcontext()
    with scope:
        scored, diagnostics = score()
        if frozen_quarterly:
            quarterly_path.write_text(
                "symbol,ann_date,end_date,roe\nAAA,20260125,20250930,8.0\n", encoding="utf-8",
            )
            score()
            np.testing.assert_equal(model.inputs[0], model.inputs[1])

    assert diagnostics["status"] == "success"
    assert [symbol for symbol, _score in scored] == ["AAA"]
    assert len(model.inputs) == (2 if frozen_quarterly else 1)
    assert model.inputs[0].shape == (1, 1)
    if ann_date == "20260125":
        assert model.inputs[0][0, 0] == (7.0 if frozen_quarterly else 99.0)
    else:
        assert np.isnan(model.inputs[0][0, 0])
    assert cache_path.read_bytes() == original_cache


def test_lgbm_ranker_rejects_missing_feature_set_version_when_no_unique_marker_cols(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": 10.0 + np.linspace(0, 1, len(dates)),
                    "high": 11.0 + np.linspace(0, 1, len(dates)),
                    "low": 9.0 + np.linspace(0, 1, len(dates)),
                    "close": 10.0 + np.linspace(0, 1, len(dates)),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date=as_of,
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["avg_amount_60d", "avg_volume_60d", "return_20d"],
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
    )

    assert scored == []
    assert diag.get("status") == "error"
    assert diag.get("reason") == "missing_feature_set_version_no_unique_marker_cols"


def test_lgbm_ranker_rejects_missing_bound_market_env_fact(
    tmp_path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    from zservices.trading.lgbm_ranker_runtime_adapters import (
        create_zservices_lgbm_ranker_runtime_adapters,
    )

    adapters = create_zservices_lgbm_ranker_runtime_adapters()
    monkeypatch.setattr(
        adapters.market_env_daily_facts,
        "load_active",
        lambda **kwargs: (
            {},
            {
                "status": "bound_range_not_covered_end",
                "model_version_id": kwargs["model_version_id"],
                "required_as_of_date": kwargs["as_of_date"],
                "actual_end_date": "2026-01-23",
            },
        ),
    )
    dates = pd.date_range("2025-09-01", periods=160, freq="D")
    dm = _StubDataManager(
        {
            "AAA": pd.DataFrame(
                {
                    "open": np.full(len(dates), 10.0),
                    "high": np.full(len(dates), 11.0),
                    "low": np.full(len(dates), 9.0),
                    "close": np.full(len(dates), 10.0),
                    "volume": np.full(len(dates), 1000.0),
                },
                index=dates,
            )
        }
    )

    from strategies.stock_selector_lgbm_ranker import score_candidates_with_lgbm_ranker

    scored, diag = score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA"],
        as_of_date="2026-01-26",
        payload={
            "model": _DummyRanker(),
            "feature_cols": ["market_env_prob_trend_up"],
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "_market_env_model_version_id_binding": "bound_v1",
            "style_fit_formal_blend_weight": 0.0,
        },
        trader_type="stable",
        runtime_adapters=adapters,
    )

    assert scored == []
    assert diag["status"] == "error"
    assert diag["reason"] == (
        "selector_bound_market_env_daily_facts_not_ready:bound_range_not_covered_end"
    )


def test_lgbm_ranker_blends_supervised_style_fit_into_formal_score(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")

    def _mk_df(base_price: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "open": base_price + np.linspace(0, 1, len(dates)),
                "high": base_price + 1.0,
                "low": base_price - 1.0,
                "close": base_price + np.linspace(0, 1, len(dates)),
                "volume": np.full(len(dates), 1000.0),
            },
            index=dates,
        )

    from strategies import stock_selector_lgbm_ranker as ranker

    monkeypatch.setattr(
        ranker,
        "_load_current_supervised_style_fit_shadow",
        lambda *, runtime_dir=None, runtime_adapters=None: {
            "status": "ok",
            "models": {"stable": {"model_path": "shadow.pkl"}},
        },
    )
    style_scores = {"AAA": 0.0, "BBB": 0.0, "CCC": 1.0}

    def _predict_style_fit(**kwargs: object) -> dict[str, object]:
        symbol = str(kwargs.get("symbol") or "")
        return {
            "score": float(style_scores.get(symbol, 0.0)),
            "raw_score": float(style_scores.get(symbol, 0.0)),
            "raw_percentile": float(style_scores.get(symbol, 0.0)),
            "score_calibration_mode": "unit_test",
            "score_source": "supervised_shadow_model",
            "model_path": "shadow.pkl",
            "label_version": "style_fit_shadow_label_trader_aligned_v1",
        }

    monkeypatch.setattr(ranker, "_predict_current_supervised_style_fit", _predict_style_fit)

    dm = _StubDataManager({"AAA": _mk_df(10.0), "BBB": _mk_df(20.0), "CCC": _mk_df(30.0)})
    scored, diag = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "BBB", "CCC"],
        as_of_date=as_of,
        payload={
            "model": _FixedScoreRanker([1.0, 0.76, 0.75]),
            "feature_cols": ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d", "return_5d"],
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.25,
        },
        trader_type="stable",
    )

    assert [symbol for symbol, _score in scored] == ["AAA", "CCC", "BBB"]
    assert diag.get("score_contract_version") == "lgbm_ranker_style_fit_formal_blend_v1"
    assert diag.get("style_fit_formal_blend_enabled") is True
    assert diag.get("style_fit_formal_blend_applied_count") == 3
    top_candidate_diagnostics = diag.get("top_candidate_diagnostics")
    assert isinstance(top_candidate_diagnostics, list)
    assert all(isinstance(row, dict) for row in top_candidate_diagnostics)
    by_symbol = {
        str(row["symbol"]): row
        for row in top_candidate_diagnostics
        if isinstance(row, dict)
    }
    ccc = by_symbol["CCC"]
    bbb = by_symbol["BBB"]
    assert ccc["score_style_fit"] == 1.0
    assert ccc["style_fit_formal_blend_applied"] is True
    assert ccc["score_lgbm_raw"] == 0.75
    ccc_score_final = ccc["score_final"]
    bbb_score_final = bbb["score_final"]
    assert isinstance(ccc_score_final, (int, float))
    assert isinstance(bbb_score_final, (int, float))
    assert ccc_score_final > bbb_score_final


def test_lgbm_ranker_fails_fast_when_formal_style_fit_model_missing(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    as_of = "2026-01-26"
    dates = pd.date_range("2025-09-01", periods=160, freq="D")

    def _mk_df(base_price: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "open": base_price + np.linspace(0, 1, len(dates)),
                "high": base_price + 1.0,
                "low": base_price - 1.0,
                "close": base_price + np.linspace(0, 1, len(dates)),
                "volume": np.full(len(dates), 1000.0),
            },
            index=dates,
        )

    from strategies import stock_selector_lgbm_ranker as ranker

    monkeypatch.setattr(
        ranker,
        "_load_current_supervised_style_fit_shadow",
        lambda *, runtime_dir=None, runtime_adapters=None: {
            "status": "not_supervised_source",
            "models": {},
        },
    )

    dm = _StubDataManager({"AAA": _mk_df(10.0), "BBB": _mk_df(20.0), "CCC": _mk_df(30.0)})
    scored, diag = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "BBB", "CCC"],
        as_of_date=as_of,
        payload={
            "model": _FixedScoreRanker([1.0, 0.76, 0.75]),
            "feature_cols": ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d", "return_5d"],
            "feature_set_version": "stock_selection_features_v11_1_energy_profile_trader_specific",
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.25,
        },
        trader_type="stable",
    )

    assert scored == []
    assert diag.get("status") == "error"
    assert diag.get("reason") == "style_fit_shadow_model_missing_for_formal_blend"
    assert diag.get("style_fit_formal_blend_enabled") is False
    assert diag.get("style_fit_formal_blend_applied_count") == 0
    assert diag.get("style_fit_formal_blend_missing_count") == 3
    assert diag.get("style_fit_shadow_model_load_status") == "not_supervised_source"
    assert diag.get("style_fit_missing_policy") == "style_fit_missing_fail_fast_for_formal_blend"


def test_style_fit_blend_weight_runtime_adapter_override_wins_without_mutating_payload() -> None:
    from strategies.stock_selector_lgbm_ranker import _resolve_style_fit_formal_blend_weight

    class _Adapters:
        style_fit_formal_blend_weight_override = 0.0

    payload = {"style_fit_formal_blend_weight": 0.25}

    assert _resolve_style_fit_formal_blend_weight(payload) == 0.25
    assert _resolve_style_fit_formal_blend_weight(payload, runtime_adapters=_Adapters()) == 0.0
    assert payload == {"style_fit_formal_blend_weight": 0.25}


def test_style_fit_adapter_metadata_override_does_not_read_formal_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import lgbm_ranker_runtime_adapters as adapters_module

    captured: dict[str, object] = {}
    metadata = {
        "style_fit_source_mode": "supervised",
        "style_fit_shadow_artifact_path": "runtime_data/research/candidate.json",
    }

    def _load_models(*, input_root: Path, registry_meta: object) -> dict[str, object]:
        captured["input_root"] = input_root
        captured["registry_meta"] = registry_meta
        return {"status": "ok", "models": {}}

    monkeypatch.setattr(
        adapters_module,
        "load_current_supervised_style_fit_shadow_models",
        _load_models,
    )
    monkeypatch.setattr(
        adapters_module,
        "StockSelectorConfigRegistry",
        lambda **_kwargs: (_ for _ in ()).throw(AssertionError("formal registry must not be read")),
    )

    adapters = adapters_module.create_zservices_lgbm_ranker_runtime_adapters(
        style_fit_shadow_metadata_override=metadata,
        style_fit_formal_blend_weight_override=0.10,
    )
    loaded = adapters.style_fit_shadow.load_current(runtime_dir=Path("runtime_data"))

    assert loaded["status"] == "ok"
    assert captured["registry_meta"] == metadata
    assert adapters.style_fit_formal_blend_weight_override == 0.10
