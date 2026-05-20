from __future__ import annotations

import pickle
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from strategies.stock_selector import create_stock_selector


class _DummyRanker:
    def predict(self, X: Any) -> np.ndarray:  # noqa: ANN401
        # Higher score for earlier rows
        n = int(getattr(X, "shape", [0])[0])
        return np.asarray(list(reversed(range(n))), dtype=float)


class _FixedScoreRanker:
    def __init__(self, scores: list[float]) -> None:
        self._scores = list(scores)

    def predict(self, X: Any) -> np.ndarray:  # noqa: ANN401
        n = int(getattr(X, "shape", [0])[0])
        return np.asarray(self._scores[:n], dtype=float)


class _StubDataManager:
    def __init__(self, data_by_symbol: dict[str, pd.DataFrame]) -> None:
        self._data = dict(data_by_symbol)

    def get_stock_data(self, symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
        return self._data.get(str(symbol), pd.DataFrame())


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
        "feature_set_version": "stock_selection_features_v2",
        "trained_at": datetime.now().isoformat(),
        "label_version": "label_v2_open_open_h5",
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
        pd.DataFrame(
            [
                {"symbol": "AAA", "margin_balance": 10.0, "margin_buy": 100.0 + i},
                {"symbol": "BBB", "margin_balance": 10.0, "margin_buy": 100.0 + i},
                {"symbol": "CCC", "margin_balance": 10.0, "margin_buy": 100.0 + i},
            ]
        ).to_csv(root / "margin" / "daily" / f"{ymd}_margin.csv", index=False)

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
        "feature_set_version": "stock_selection_features_v3",
        "industry_code_map": {"银行": 0},
        "trained_at": datetime.now().isoformat(),
        "label_version": "label_v2_open_open_h5",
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


def test_lgbm_ranker_v3_train_predict_smoke(tmp_path, monkeypatch) -> None:
    """A-T2（最小闭环）：训练一个小 LGBMRanker(v3 schema) -> 用 v3 推理侧评分不报错。"""
    try:
        from lightgbm.sklearn import LGBMRanker
    except Exception:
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
        "feature_set_version": "stock_selection_features_v3",
        "industry_code_map": {"银行": 0},
        "label_version": "label_v2_open_open_h5",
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
                "market_risk_level": "low",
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
        "feature_set_version": "stock_selection_features_v5",
        "industry_code_map": {"银行": 0},
        "label_version": "label_v2_open_open_h5",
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


def test_lgbm_ranker_infers_v5_from_unique_marker_cols_when_version_missing(tmp_path, monkeypatch) -> None:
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
        },
        trader_type="stable",
    )

    assert diag.get("status") == "success"
    assert diag.get("feature_set_version") == "stock_selection_features_v5"
    assert diag.get("feature_set_version_source") == "inferred_from_v5_marker_cols"
    assert diag.get("feature_set_lifecycle") == "history_only"
    assert diag.get("feature_set_history_only") is True
    assert len(scored) == 1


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
            "feature_set_version": "stock_selection_features_v11_structure_stable_heat",
            "label_version": "label_v7_industry_neutral_quality_guard_v2_h12",
        },
        trader_type="stable",
    )

    assert diag.get("status") == "success"
    assert diag.get("feature_set_version") == "stock_selection_features_v11_structure_stable_heat"
    assert diag.get("feature_set_lifecycle") == "history_only"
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
        },
        trader_type="trend",
    )

    assert diag.get("status") == "success"
    assert diag.get("feature_set_version") == "stock_selection_features_v11_1_energy_profile_trader_specific"
    assert diag.get("feature_set_lifecycle") == "formal"
    assert len(scored) == 1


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
        },
        trader_type="stable",
    )

    assert scored == []
    assert diag.get("status") == "error"
    assert diag.get("reason") == "missing_feature_set_version_no_unique_marker_cols"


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
        lambda *, runtime_dir=None: {"status": "ok", "models": {"stable": {"model_path": "shadow.pkl"}}},
    )
    style_scores = {"AAA": 0.0, "BBB": 0.0, "CCC": 1.0}

    def _predict_style_fit(**kwargs: Any) -> dict[str, Any]:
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
            "feature_set_version": "stock_selection_features_v2",
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.25,
        },
        trader_type="stable",
    )

    assert [symbol for symbol, _score in scored] == ["AAA", "CCC", "BBB"]
    assert diag.get("score_contract_version") == "lgbm_ranker_style_fit_formal_blend_v1"
    assert diag.get("style_fit_formal_blend_enabled") is True
    assert diag.get("style_fit_formal_blend_applied_count") == 3
    by_symbol = {row["symbol"]: row for row in diag.get("top_candidate_diagnostics") or []}
    assert by_symbol["CCC"]["score_style_fit"] == 1.0
    assert by_symbol["CCC"]["style_fit_formal_blend_applied"] is True
    assert by_symbol["CCC"]["score_lgbm_raw"] == 0.75
    assert by_symbol["CCC"]["score_final"] > by_symbol["BBB"]["score_final"]


def test_lgbm_ranker_falls_back_to_lgbm_percentile_without_supervised_style_fit(tmp_path, monkeypatch) -> None:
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
        lambda *, runtime_dir=None: {"status": "not_supervised_source", "models": {}},
    )

    dm = _StubDataManager({"AAA": _mk_df(10.0), "BBB": _mk_df(20.0), "CCC": _mk_df(30.0)})
    scored, diag = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "BBB", "CCC"],
        as_of_date=as_of,
        payload={
            "model": _FixedScoreRanker([1.0, 0.76, 0.75]),
            "feature_cols": ["avg_amount_60d", "avg_volume_60d", "volatility_20d", "return_20d", "return_5d"],
            "feature_set_version": "stock_selection_features_v2",
            "label_version": "label_v2_open_open_h5",
            "style_fit_formal_blend_weight": 0.25,
        },
        trader_type="stable",
    )

    assert [symbol for symbol, _score in scored] == ["AAA", "BBB", "CCC"]
    assert diag.get("style_fit_formal_blend_enabled") is False
    assert diag.get("style_fit_formal_blend_applied_count") == 0
    assert diag.get("style_fit_shadow_model_load_status") == "not_supervised_source"
    by_symbol = {row["symbol"]: row for row in diag.get("top_candidate_diagnostics") or []}
    assert by_symbol["AAA"]["score_final"] == 1.0
    assert by_symbol["CCC"]["score_final"] == 0.0
    assert by_symbol["CCC"]["score_style_fit_source"] == "missing_supervised_shadow_model"


def test_lgbm_ranker_applies_stable_selector_rerank_v4_when_boundary_candidate_is_eligible(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from strategies import stock_selector_lgbm_ranker as ranker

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

    monkeypatch.setattr(
        ranker,
        "_load_current_supervised_style_fit_shadow",
        lambda *, runtime_dir=None: {"status": "not_supervised_source", "models": {}},
    )

    class _MarketFacts:
        def build(self, *, as_of_date: str) -> dict[str, Any]:
            return {
                "multi_index_read": {
                    "status": "ready",
                    "bucket_4_state": "normal",
                    "reason": "unit_test",
                    "cap_if_promoted": 0.30,
                    "facts_only": True,
                    "no_behavior_change": True,
                }
            }

    monkeypatch.setattr(ranker, "_get_market_index_risk_facts_adapter", lambda: _MarketFacts())
    monkeypatch.setattr(
        ranker,
        "_get_market_env_daily_facts_adapter",
        lambda: type("EnvFacts", (), {"load_active": staticmethod(lambda **kwargs: ({}, {"status": "ready"}))})(),
    )
    monkeypatch.setattr(
        ranker,
        "_get_stock_behavior_adapter",
        lambda: type(
            "BehaviorAdapter",
            (),
            {
                "create_provider": staticmethod(lambda: object()),
                "get_stock_behavior_row": staticmethod(lambda **kwargs: {}),
            },
        )(),
    )
    monkeypatch.setattr(
        ranker,
        "build_stock_selection_features_v10_1_market_heat_plus_structure_candidate",
        lambda **kwargs: (
            {
                "avg_amount_60d": 1.0,
                "relative_strength_20d": 0.04,
                "return_20d": 0.08,
                "ma_spread_5_20": 0.02,
                "trend_persistence_10d": 0.7,
                "atr_20d": 2.0,
                "pb": 2.0,
                "ps_ttm": 3.0,
                "volatility_20d": 0.03,
            }
            if float(kwargs["ohlcv_df"]["open"].iloc[0]) < 25.0
            else {
                "avg_amount_60d": 1.0,
                "relative_strength_20d": 0.05,
                "return_20d": 0.09,
                "ma_spread_5_20": 0.03,
                "trend_persistence_10d": 0.8,
                "atr_20d": 2.5,
                "pb": 2.5,
                "ps_ttm": 3.5,
                "volatility_20d": 0.03,
            }
        ),
    )

    dm = _StubDataManager({"AAA": _mk_df(10.0), "CCC": _mk_df(20.0), "BBB": _mk_df(30.0)})
    scored, diag = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "CCC", "BBB"],
        as_of_date=as_of,
        payload={
            "model": _FixedScoreRanker([1.0, 0.0, 0.1]),
            "feature_cols": ["avg_amount_60d"],
            "feature_set_version": "stock_selection_features_v11_structure_stable_heat",
            "label_version": "label_v7_industry_neutral_quality_guard_v2_h12",
            "_runtime_selector_config": {
                "stable_selector_rerank_v4": {
                    "enabled": True,
                    "rule_id": "stable_selector_boundary_rerank_v4",
                    "selection_topn": 2,
                    "candidate_rank_max": 3,
                    "final_rank_min": 3,
                    "final_rank_max": 3,
                }
            },
        },
        trader_type="stable",
    )

    assert [symbol for symbol, _score in scored] == ["AAA", "CCC", "BBB"]
    rerank_diag = diag.get("stable_selector_rerank_v4") or {}
    assert rerank_diag.get("enabled") is True
    assert rerank_diag.get("applied") is True
    assert rerank_diag.get("market_bucket_4_state") == "normal"
    assert rerank_diag.get("promoted_symbols") == ["CCC"]
    by_symbol = {row["symbol"]: row for row in diag.get("top_candidate_diagnostics") or []}
    assert by_symbol["CCC"]["stable_selector_rerank_v4_applied"] is True
    assert by_symbol["CCC"]["score_final"] > by_symbol["BBB"]["score_final"]


def test_lgbm_ranker_stable_selector_rerank_v4_respects_normal_vol_guard_and_nonstable_boundary(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    from strategies import stock_selector_lgbm_ranker as ranker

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

    monkeypatch.setattr(
        ranker,
        "_load_current_supervised_style_fit_shadow",
        lambda *, runtime_dir=None: {"status": "not_supervised_source", "models": {}},
    )
    monkeypatch.setattr(
        ranker,
        "_get_market_index_risk_facts_adapter",
        lambda: type(
            "MarketFacts",
            (),
            {
                "build": staticmethod(
                    lambda *, as_of_date: {
                        "multi_index_read": {
                            "status": "ready",
                            "bucket_4_state": "normal",
                            "reason": "unit_test",
                            "cap_if_promoted": 0.30,
                            "facts_only": True,
                            "no_behavior_change": True,
                        }
                    }
                )
            },
        )(),
    )
    monkeypatch.setattr(
        ranker,
        "_get_market_env_daily_facts_adapter",
        lambda: type("EnvFacts", (), {"load_active": staticmethod(lambda **kwargs: ({}, {"status": "ready"}))})(),
    )
    monkeypatch.setattr(
        ranker,
        "_get_stock_behavior_adapter",
        lambda: type(
            "BehaviorAdapter",
            (),
            {
                "create_provider": staticmethod(lambda: object()),
                "get_stock_behavior_row": staticmethod(lambda **kwargs: {}),
            },
        )(),
    )
    monkeypatch.setattr(
        ranker,
        "build_stock_selection_features_v10_1_market_heat_plus_structure_candidate",
        lambda **kwargs: (
            {
                "avg_amount_60d": 1.0,
                "relative_strength_20d": 0.04,
                "return_20d": 0.08,
                "ma_spread_5_20": 0.02,
                "trend_persistence_10d": 0.7,
                "atr_20d": 2.0,
                "pb": 2.0,
                "ps_ttm": 3.0,
                "volatility_20d": 0.03 if float(kwargs["ohlcv_df"]["open"].iloc[0]) < 15.0 else 0.015,
            }
        ),
    )

    payload = {
        "model": _FixedScoreRanker([1.0, 0.0, 0.1]),
        "feature_cols": ["avg_amount_60d"],
        "feature_set_version": "stock_selection_features_v11_structure_stable_heat",
        "label_version": "label_v7_industry_neutral_quality_guard_v2_h12",
        "_runtime_selector_config": {
            "stable_selector_rerank_v4": {
                "enabled": True,
                "rule_id": "stable_selector_boundary_rerank_v4",
                "selection_topn": 2,
                "candidate_rank_max": 3,
                "final_rank_min": 3,
                "final_rank_max": 3,
            }
        },
    }
    dm = _StubDataManager({"AAA": _mk_df(10.0), "CCC": _mk_df(20.0), "BBB": _mk_df(30.0)})

    scored_stable, diag_stable = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "CCC", "BBB"],
        as_of_date=as_of,
        payload=payload,
        trader_type="stable",
    )
    assert [symbol for symbol, _score in scored_stable] == ["AAA", "BBB", "CCC"]
    assert (diag_stable.get("stable_selector_rerank_v4") or {}).get("applied") is False

    scored_trend, diag_trend = ranker.score_candidates_with_lgbm_ranker(
        data_manager=dm,
        candidates=["AAA", "CCC", "BBB"],
        as_of_date=as_of,
        payload=payload,
        trader_type="trend",
    )
    assert [symbol for symbol, _score in scored_trend] == ["AAA", "BBB", "CCC"]
    assert (diag_trend.get("stable_selector_rerank_v4") or {}).get("enabled") is False
