"""
文件路径：tests/unit/zservices/training/test_rl_training_runtime_market_env.py
文件名：test_rl_training_runtime_market_env.py
文件职责：验证 RL 训练侧 MarketEnv 挂接按训练版本绑定读取，避免 active 指针改写历史输入。
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from tests.unit.zservices.market_env_training_runtime_test_helpers import install_market_env_test_calendar


class _StubMarketEnvService:
    config: object = object()
    _is_model_loaded = False

    def load_model(self, model_path: str, *, version: str) -> None:
        _ = model_path, version

    def extract_market_features(self, *, index_data: pd.DataFrame, timestamp: datetime) -> object:
        _ = index_data, timestamp
        return {"ok": 1.0}

    def is_model_trained(self) -> bool:
        return False

    def _predict_with_model(self, features: object) -> object:
        _ = features
        return {}

    def _normalize_probability_distribution(self, value: object, *, preferred_env: object = None) -> object:
        _ = preferred_env
        return value

    def _fallback_prediction(self, features: object) -> object:
        _ = features
        raise AssertionError("rule fallback prediction must not be used for training features")


class _NoLoadDataManager:
    def __init__(self, load_calls: dict[str, int]) -> None:
        self._load_calls = load_calls

    def load_index_data(
        self,
        symbol: str,
        *,
        start_date: str,
        end_date: str,
        with_indicators: bool,
    ) -> pd.DataFrame | None:
        _ = symbol, start_date, end_date, with_indicators
        self._load_calls["count"] += 1
        raise AssertionError("should not hit runtime recompute when cache is ready")


def _require_int(value: object) -> int:
    assert isinstance(value, int)
    return value


@pytest.mark.parametrize("missing_boundary", ["", "start", "end"])
def test_bound_market_env_preflight_consumes_loader_calendar_range_proof(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    missing_boundary: str,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.training import rl_training_runtime_market_env as mod

    version = "test_bound_calendar_range"
    symbol_map = {
        "000001.SZ": pd.DataFrame({"close": [10.0]}, index=pd.to_datetime(["2024-12-13"]))
    }
    # The warm-up starts on a weekend followed by two closed weekdays.
    dates = install_market_env_test_calendar(
        tmp_path, monkeypatch, "2024-09-14", "2024-12-16",
        closed_days=("2024-09-16", "2024-09-17"),
    )
    source = pd.DataFrame(
        {"market_env_model_version_id": [version] * len(dates)},
        index=dates,
    )
    if missing_boundary == "start":
        source = source.iloc[1:]
    elif missing_boundary == "end":
        source = source.loc[source.index != pd.Timestamp("2024-12-13")]
    monkeypatch.setattr(
        mod, "resolve_market_env_model_context",
        lambda requested: {"status": "ready", "model_version_id": requested},
    )
    calls = {"count": 0}
    with facts.use_bound_market_env_daily_facts_frames(frames={("000001.SH", version): source}):
        preflight = mod._build_market_env_preflight_summary(
            symbol_map=symbol_map, index_symbol="000001.SH", lookback_days=45, model_version_id=version,
        )
        frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
            symbol_map=symbol_map, data_manager=_NoLoadDataManager(calls),
            market_env_service=_StubMarketEnvService(), index_symbol="000001.SH",
            lookback_days=45, market_env_model_version_id=version,
        )
        out = mod._reconcile_market_env_preflight_effective_state(preflight=preflight, frame_diag=diag)
        repeated = mod._reconcile_market_env_preflight_effective_state(preflight=preflight, frame_diag=diag)

    assert calls["count"] == 0
    assert repeated == out
    assert out["required_range_start"] == "2024-09-14"
    if missing_boundary:
        assert frame.empty
        assert out["effective_ready"] is False
        assert out["effective_status"] == "bound_trade_date_coverage_invalid"
    else:
        assert not frame.empty
        assert diag["requested_start_date"] == "2024-09-14"
        assert diag["feature_trade_date_min"] == "2024-09-18"
        assert out["effective_ready"] is True
        assert out["effective_status"] == "ready"
        assert out["effective_reason"] == ""


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("status", "missing"), ("requested_start_date", ""),
        ("requested_start_date", "2024-09-15"), ("requested_end_date", ""),
        ("requested_end_date", "2024-12-14"), ("model_version_id", "other"),
        ("model_version_id", ""), ("cache_source", ""),
        ("cache_source", "recomputed_runtime"), ("feature_trade_date_min", ""),
        ("feature_trade_date_max", ""), ("feature_rows_built", 0),
    ],
)
def test_bound_market_env_calendar_range_shortcut_requires_matching_proof(field: str, value: object) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    preflight = {
        "ready": True, "status": "ready", "reason": "",
        "model_version_id": "test_bound_calendar_range",
        "required_range_start": "2024-09-14", "required_range_end": "2024-12-13",
    }
    diag: dict[str, object] = {
        "status": "ready", "cache_source": "bound_market_env_daily_facts",
        "model_version_id": "test_bound_calendar_range", "feature_rows_built": 3,
        "requested_start_date": "2024-09-14", "requested_end_date": "2024-12-13",
        "feature_trade_date_min": "2024-09-18", "feature_trade_date_max": "2024-12-13",
    }
    diag[field] = value

    out = mod._reconcile_market_env_preflight_effective_state(preflight=preflight, frame_diag=diag)

    assert out["effective_ready"] is False
    assert out["effective_status"] != "ready"
    assert out["effective_reason"]


def test_predict_market_env_feature_row_does_not_call_rule_fallback_when_model_missing() -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    from zservices.training import rl_training_runtime_market_env as mod

    row = mod._predict_market_env_feature_row(
        market_env_service=_StubMarketEnvService(),
        index_window=pd.DataFrame({"close": [100.0 + float(i) for i in range(20)]}),
        timestamp=pd.Timestamp("2026-01-20").to_pydatetime(),
    )

    assert sorted(row) == sorted(str(name) for name in D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)


def test_build_market_env_feature_frame_for_symbol_map_prefers_cached_daily_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    sym_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }
    cached_frame = pd.DataFrame(
        {
            "market_env_model_version_id": ["market_env_v_active_01"] * 4,
            "market_env_confidence": [0.8, 0.8, 0.8, 0.8],
            "market_trend_direction": ["upward", "upward", "upward", "upward"],
            "market_volatility_state": ["low", "low", "low", "low"],
            "market_env_probability_distribution_json": [
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
                '{"high_volatility":0.05,"low_volatility":0.15,"trend_up":0.65,"trend_down":0.05,"neutral":0.10}',
            ],
        },
        index=pd.to_datetime(["2025-09-01", "2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    load_calls = {"count": 0}

    monkeypatch.setattr(mod, "_resolve_active_market_env_version_id", lambda: "market_env_v_active_01")
    monkeypatch.setattr(
        mod,
        "load_market_env_daily_facts_frame",
        lambda **kwargs: (cached_frame, {"status": "ready", "path": "runtime_data/market_env_daily_facts/mock.csv"}),
    )

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=sym_map,
        data_manager=_NoLoadDataManager(load_calls),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
    )

    assert not frame.empty
    assert load_calls["count"] == 0
    assert str(diag.get("cache_source") or "") == "market_env_daily_facts"
    assert str(diag.get("cache_source_semantics") or "") == "formal_daily_facts_cache_read"
    assert str(diag.get("model_version_id") or "") == "market_env_v_active_01"


def test_build_market_env_feature_frame_uses_date_column_with_range_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    dates = pd.date_range("2026-01-10", periods=3, freq="D")
    cached_frame = pd.DataFrame(
        {
            "market_env_model_version_id": ["market_env_v_bound"] * len(dates),
            "market_env_confidence": [0.8] * len(dates),
            "market_trend_direction": ["upward"] * len(dates),
            "market_volatility_state": ["low"] * len(dates),
            "market_env_probability_distribution_json": ["{}"] * len(dates),
        },
        index=dates,
    )
    symbol_frame = pd.DataFrame(
        {"date": dates, "close": [1.0, 2.0, 3.0]},
    )

    monkeypatch.setattr(
        mod,
        "load_bound_market_env_daily_facts_frame",
        lambda **kwargs: (cached_frame, {"status": "ready", "path": "bound.csv"}),
    )

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map={"000001": symbol_frame},
        data_manager=_NoLoadDataManager({"count": 0}),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id="market_env_v_bound",
    )

    assert not frame.empty
    assert str(diag["range_start"]) == "2025-05-15"
    assert str(diag["range_end"]) == "2026-01-12"


def test_build_market_env_feature_frame_rejects_numeric_index_without_date() -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map={"000001": pd.DataFrame({"close": [1.0, 2.0]})},
        data_manager=_NoLoadDataManager({"count": 0}),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id="market_env_v_bound",
    )

    assert frame.empty
    assert str(diag["reason"]) == "symbol_map_trade_date_missing"


def test_build_market_env_feature_frame_for_symbol_map_uses_explicit_bound_version(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    sym_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }
    cached_frame = pd.DataFrame(
        {
            "market_env_model_version_id": ["market_env_v_frozen_01"] * 3,
            "market_env_confidence": [0.8, 0.8, 0.8],
            "market_trend_direction": ["upward", "upward", "upward"],
            "market_volatility_state": ["low", "low", "low"],
            "market_env_probability_distribution_json": ["{}", "{}", "{}"],
        },
        index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    load_calls = {"count": 0}

    monkeypatch.setattr(
        mod,
        "_resolve_active_market_env_version_id",
        lambda: (_ for _ in ()).throw(AssertionError("bound read must not resolve active pointer")),
    )
    monkeypatch.setattr(
        mod,
        "load_bound_market_env_daily_facts_frame",
        lambda **kwargs: (cached_frame, {"status": "ready", "path": "runtime_data/market_env_daily_facts/frozen.csv"}),
    )

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=sym_map,
        data_manager=_NoLoadDataManager(load_calls),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id="market_env_v_frozen_01",
    )

    assert not frame.empty
    assert load_calls["count"] == 0
    assert str(diag.get("cache_source") or "") == "bound_market_env_daily_facts"
    assert str(diag.get("model_version_id") or "") == "market_env_v_frozen_01"


def test_bound_market_env_frame_does_not_fallback_to_runtime_recompute(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    sym_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }
    load_calls = {"count": 0}
    monkeypatch.setattr(
        mod,
        "load_bound_market_env_daily_facts_frame",
        lambda **kwargs: (pd.DataFrame(), {"status": "bound_range_not_covered_end"}),
    )

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=sym_map,
        data_manager=_NoLoadDataManager(load_calls),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id="market_env_v_frozen_01",
    )

    assert frame.empty
    assert load_calls["count"] == 0
    assert str(diag.get("reason") or "") == "bound_range_not_covered_end"


def test_missing_bound_market_env_facts_rebuilds_run_local_and_records_digest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    version = "market_env_v_frozen_run_local"
    dates = pd.bdate_range("2024-01-01", "2026-01-12")
    source = pd.DataFrame(
        {
            "market_env_model_version_id": [version] * len(dates),
            "market_env_confidence": [0.7] * len(dates),
            "market_trend_direction": ["upward"] * len(dates),
            "market_volatility_state": ["medium"] * len(dates),
            "market_env_probability_distribution_json": ["{}"] * len(dates),
        },
        index=dates,
    )
    rebuild_calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        mod,
        "load_bound_market_env_daily_facts_frame",
        lambda **kwargs: (pd.DataFrame(), {"status": "bound_data_file_missing", "path": "missing.csv", **kwargs}),
    )

    def _rebuild(**kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        rebuild_calls.append(dict(kwargs))
        return source.copy(deep=True), {
            "status": "ready",
            "source": "research_run_local_facts",
            "model_version_id": version,
            "index_symbol": "000001.SH",
            "actual_end_date": "2026-01-12",
            "pointer_updated": False,
        }

    monkeypatch.setattr(
        mod,
        "resolve_market_env_model_context",
        lambda version_id: {
            "status": "ready",
            "model_version_id": version_id,
            "model_training_sample_end_date": "2025-04-30",
        },
    )
    monkeypatch.setattr(mod, "build_market_env_daily_facts_frame_for_model_version", _rebuild)
    symbol_map = {
        "000001": pd.DataFrame(
            {"close": [10.0]},
            index=pd.to_datetime(["2026-01-12"]),
        )
    }

    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=symbol_map,
        data_manager=_NoLoadDataManager({"count": 0}),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id=version,
    )

    assert not frame.empty
    assert len(rebuild_calls) == 1
    assert rebuild_calls[0]["model_version_id"] == version
    assert rebuild_calls[0]["as_of_date"] == "2026-01-12"
    assert diag["run_local_rebuild"] is True
    assert diag["formal_global_facts_unchanged"] is True
    assert diag["cache_source_human_read"] == "绑定 facts 缺失或截止日覆盖不足，沿 canonical builder 在本次运行内存重建；不写全局 facts 或 pointer。"
    digest = diag["frame_content_digest"]
    assert isinstance(digest, dict)
    assert len(str(digest.get("sha256") or "")) == 64
    assert diag["feature_trade_date_max"] == "2026-01-12"
    assert diag["feature_trade_date_min"] == "2025-05-19"
    assert diag["pit_cutoff_date"] == "2026-01-12"
    assert diag["model_training_sample_end_date"] == "2025-04-30"
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        _build_symbol_frame_map_content_digest,
    )

    assert diag["frame_content_digest"] == _build_symbol_frame_map_content_digest(
        {"000001.SH": frame}, stage="bound_market_env_source"
    )
    effective = mod._reconcile_market_env_preflight_effective_state(
        preflight={
            "ready": False,
            "status": "bound_data_file_missing",
            "reason": "bound_data_file_missing",
            "model_version_id": version,
            "required_range_start": "2025-05-17",
            "required_range_end": "2026-01-12",
        },
        frame_diag=diag,
    )
    assert effective["effective_ready"] is True
    assert effective["effective_source"] == "bound_market_env_run_local_rebuild"


@pytest.mark.parametrize(
    ("cache_status", "fit_end", "rebuild_expected"),
    [
        ("bound_data_file_missing", "2025-04-30", True),
        ("bound_data_file_missing", "not-a-date", False),
        ("bound_data_file_missing", "2026-01-13", False),
        ("bound_data_file_invalid", "2025-04-30", False),
        ("bound_data_file_empty", "2025-04-30", False),
        ("bound_data_model_version_mismatch", "2025-04-30", False),
        ("bound_range_not_covered_start", "2025-04-30", False),
        ("bound_range_not_covered_end", "2025-04-30", True),
        ("bound_range_not_covered_end", "2026-01-13", False),
    ],
)
def test_bound_market_env_rebuild_accepts_only_missing_or_end_incomplete_pit_facts(
    monkeypatch: pytest.MonkeyPatch,
    cache_status: str,
    fit_end: str,
    rebuild_expected: bool,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    rebuild_calls: list[dict[str, object]] = []
    version = "market_env_v_frozen_run_local"
    dates = pd.date_range("2025-05-17", "2026-01-12", freq="D")
    source = pd.DataFrame(
        {
            "market_env_model_version_id": [version] * len(dates),
            "market_env_confidence": [0.7] * len(dates),
            "market_trend_direction": ["upward"] * len(dates),
            "market_volatility_state": ["medium"] * len(dates),
            "market_env_probability_distribution_json": ["{}"] * len(dates),
        },
        index=dates,
    )

    def _rebuild(**kwargs: object) -> tuple[pd.DataFrame, dict[str, object]]:
        rebuild_calls.append(dict(kwargs))
        return source.copy(deep=True), {
            "status": "ready",
            "model_version_id": version,
            "index_symbol": "000001.SH",
            "actual_end_date": "2026-01-12",
        }

    monkeypatch.setattr(
        mod,
        "load_bound_market_env_daily_facts_frame",
        lambda **kwargs: (pd.DataFrame(), {"status": cache_status}),
    )
    monkeypatch.setattr(
        mod,
        "resolve_market_env_model_context",
        lambda version_id: {
            "status": "ready",
            "model_version_id": version_id,
            "model_training_sample_end_date": fit_end,
        },
    )
    monkeypatch.setattr(mod, "build_market_env_daily_facts_frame_for_model_version", _rebuild)
    symbol_map = {
        "000001": pd.DataFrame(
            {"close": [10.0]},
            index=pd.to_datetime(["2026-01-12"]),
        )
    }

    frame, _diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map=symbol_map,
        data_manager=_NoLoadDataManager({"count": 0}),
        market_env_service=_StubMarketEnvService(),
        index_symbol="000001.SH",
        lookback_days=120,
        market_env_model_version_id=version,
    )

    assert bool(rebuild_calls) is rebuild_expected
    assert bool(frame.empty) is not rebuild_expected


@pytest.mark.parametrize(
    ("defect", "build_calls", "effective_ready"),
    [("tail", 1, True), ("middle", 0, False), ("duplicate", 0, False), ("rebuilt_gap", 1, False)],
)
def test_strict_bound_facts_only_rebuild_a_missing_tail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, defect: str, build_calls: int, effective_ready: bool,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.training import rl_training_runtime_market_env as mod

    version, index = "market_env_frozen", "000001.SH"
    start, end = "2026-01-03", "2026-01-12"
    dates = install_market_env_test_calendar(tmp_path, monkeypatch, "2026-01-02", end)
    source = pd.DataFrame({"market_env_model_version_id": version}, index=dates)
    cached = source.iloc[:-1]
    if defect == "middle":
        cached = cached.drop(dates[2])
    elif defect == "duplicate":
        cached = pd.concat([cached, cached.iloc[[2]]])
    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    cached.to_csv(tmp_path / f"market_env_daily_facts__{index}__{version}.csv")
    monkeypatch.setattr(
        mod, "resolve_market_env_model_context",
        lambda requested: {"status": "ready", "model_version_id": requested, "model_training_sample_end_date": "2025-12-31"},
    )
    attempts: list[dict[str, object]] = []

    def rebuild(**request: object) -> tuple[pd.DataFrame, dict[str, object]]:
        attempts.append(request)
        return (source.drop(dates[2]) if defect == "rebuilt_gap" else source), {
            "status": "ready", "model_version_id": version, "index_symbol": index,
        }

    monkeypatch.setattr(mod, "build_market_env_daily_facts_frame_for_model_version", rebuild)
    frame, diag = mod._build_market_env_feature_frame_for_symbol_map(
        symbol_map={"000001.SZ": pd.DataFrame({"close": [10.0]}, index=pd.to_datetime([end]))},
        data_manager=_NoLoadDataManager({"count": 0}), market_env_service=_StubMarketEnvService(),
        index_symbol=index, lookback_days=120, market_env_model_version_id=version,
        required_start_date=start, required_end_date=end, allow_bound_facts_tail_rebuild=True,
    )
    effective = mod._reconcile_market_env_preflight_effective_state(
        preflight={"model_version_id": version, "required_range_start": start, "required_range_end": end},
        frame_diag=diag,
    )
    assert attempts == [{"model_version_id": version, "index_symbol": index, "as_of_date": end, "lookback_days": 120}] * build_calls
    assert effective["effective_ready"] is effective_ready
    if effective_ready:
        pd.testing.assert_index_equal(frame.index, dates[1:])
        assert diag["cache_source"] == "bound_market_env_run_local_rebuild"
    else:
        assert frame.empty


def test_prepared_training_identity_binds_market_env_source_identity() -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        _validate_formal_repeat_prepared_data_identity,
    )

    digest = {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "stage": "bound_market_env_source",
        "sha256": "a" * 64,
        "symbol_count": 1,
        "row_count": 20,
        "column_count_min": 4,
        "column_count_max": 4,
        "pandas_version": pd.__version__,
    }
    market_env_identity = {
        "model_version_id": "market_env_v_frozen",
        "index_symbol": "000001.SH",
        "range_start": "2025-05-17",
        "range_end": "2026-01-12",
        "pit_cutoff_date": "2026-01-12",
        "model_training_sample_end_date": "2025-04-30",
        "frame_content_digest": digest,
    }
    identity = {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "execution_facts": {
            "contract_version": "training_tradability_snapshots_v1",
            "sha256": "d" * 64,
            "date_count": 1,
            "date_start": "20260112",
            "date_end": "20260112",
        },
        "stage1_broad": {
            "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
            "stage": "stage1_broad",
            "sha256": "b" * 64,
            "symbol_count": 1,
            "row_count": 1,
            "pandas_version": pd.__version__,
        },
        "stage2_fine": {
            "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
            "stage": "stage2_fine",
            "sha256": "c" * 64,
            "symbol_count": 1,
            "row_count": 1,
            "pandas_version": pd.__version__,
        },
        "market_env_bound_input": market_env_identity,
    }
    prior_identity = {
        **identity,
        "market_env_bound_input": {**market_env_identity},
    }
    meta = {
        "enable_market_env_features": True,
        "schedule_mode": "formal",
        "repeat_index": 2,
        "formal_repeat_confirmation_required": True,
        "prepared_training_data_identity": identity,
        "relative_cross_seed_prior": {
            "identity": {"selection_identity": {"prepared_training_data_identity": prior_identity}}
        },
    }
    _validate_formal_repeat_prepared_data_identity(meta=meta)
    changed = {**identity, "market_env_bound_input": {**market_env_identity, "model_version_id": "other_version"}}
    with pytest.raises(ValueError, match="identity_mismatch"):
        _validate_formal_repeat_prepared_data_identity(
            meta={**meta, "prepared_training_data_identity": changed}
        )
    non_pit_identity = {
        **identity,
        "market_env_bound_input": {
            **market_env_identity,
            "model_training_sample_end_date": "2026-02-01",
        },
    }
    with pytest.raises(ValueError, match="not_point_in_time"):
        _validate_formal_repeat_prepared_data_identity(
            meta={**meta, "prepared_training_data_identity": non_pit_identity}
        )


def test_build_market_env_feature_frame_uses_single_active_model_and_records_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from strategies.ai_traders.trader_stable_observation import D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES
    from zservices.training import rl_training_runtime_market_env as mod

    index_df = pd.DataFrame(
        {
            "trade_date": pd.date_range("2026-01-01", periods=25, freq="D"),
            "close": [100.0 + float(i) for i in range(25)],
        }
    )

    monkeypatch.setattr(
        mod,
        "_resolve_active_market_env_version_id",
        lambda: "market_env_v_active_01",
    )
    monkeypatch.setattr(mod, "_load_market_env_service_for_version", lambda *, version_id, cache: {"version_id": version_id})

    def _fake_predict_market_env_feature_row(
        *,
        market_env_service: _StubMarketEnvService,
        index_window: pd.DataFrame,
        timestamp: datetime,
    ) -> dict[str, float]:
        _ = market_env_service, index_window, timestamp
        return {
            str(name): float(idx + 1)
            for idx, name in enumerate(D1_MARKET_ENV_PROBABILITY_FEATURE_NAMES)
        }

    monkeypatch.setattr(mod, "_predict_market_env_feature_row", _fake_predict_market_env_feature_row)

    out, diag = mod._build_market_env_feature_frame(
        index_df=index_df,
        market_env_service=_StubMarketEnvService(),
        lookback_days=20,
    )

    assert _require_int(diag["rows_total"]) == 25
    assert _require_int(diag["active_model_rows"]) == 6
    assert _require_int(diag["fallback_rows"]) == 19
    assert str(diag["active_model_rows_semantics"]) == "rows_using_active_market_env_model_features"
    assert str(diag["fallback_rows_semantics"]) == "rows_using_default_readback_features_only"
    assert bool(diag["active_model_loaded"]) is True
    assert str(diag["active_model_version_id"]) == "market_env_v_active_01"

    assert str(out.loc[pd.Timestamp("2026-01-21"), "market_env_model_version_id"]) == "market_env_v_active_01"
    assert str(out.loc[pd.Timestamp("2026-01-22"), "market_env_model_version_id"]) == "market_env_v_active_01"
    assert str(out.loc[pd.Timestamp("2026-01-25"), "market_env_model_version_id"]) == "market_env_v_active_01"


def test_resolve_active_market_env_version_id_does_not_fallback_to_registry_current(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_active_market_env_model_context",
        lambda: {"status": "active_model_pointer_unavailable"},
    )

    version_id = mod._resolve_active_market_env_version_id()
    assert version_id == ""


def test_resolve_active_market_env_version_id_uses_pit_resolver_when_as_of_is_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    seen: list[str] = []

    def _resolve_pit(as_of_date: str) -> dict[str, object]:
        seen.append(as_of_date)
        return {"status": "ready", "model_version_id": "market_env_v_pit_01"}

    monkeypatch.setattr(mod, "resolve_market_env_model_context_for_as_of", _resolve_pit)

    version_id = mod._resolve_active_market_env_version_id(as_of_date="2026-10-09")

    assert version_id == "market_env_v_pit_01"
    assert seen == ["2026-10-09"]


def test_attach_market_env_feature_frame_to_symbol_map_supports_raw_env_facts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES
    from zservices.training import rl_training_runtime_market_env as mod

    frame = pd.DataFrame(
        {
            "market_env_probability_missing_flag": [0.0, 0.0, 0.0],
            "close": [100.0, 102.0, 101.0],
        },
        index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    symbol_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }

    out_map, diag = mod._attach_market_env_feature_frame_to_symbol_map(
        symbol_map=symbol_map,
        market_env_frame=frame,
        probe_feature_names=None,
        enable_market_env_raw_facts=True,
    )

    out = out_map["000001"]
    for name in D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES:
        assert name in out.columns
    assert _require_int(diag["injected_feature_count"]) == len(D1_MARKET_ENV_RAW_FACTS_FEATURE_NAMES)
    assert str(diag["market_env_feature_mode"]) == "raw_env_facts"


def test_attach_market_env_feature_frame_aligns_suspended_symbol_without_future_bar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    calendar = pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12", "2026-01-13"])
    frame = pd.DataFrame(
        {"market_env_probability_missing_flag": [0.1, 0.2, 0.3, 0.4]},
        index=calendar,
    )
    symbol_map = {
        "active": pd.DataFrame(
            {"open": [10.0, 11.0, 12.0, 13.0], "close": [10.0, 11.0, 12.0, 13.0], "volume": [100.0] * 4},
            index=calendar,
        ),
        "suspended": pd.DataFrame(
            {"open": [20.0, 22.0], "close": [20.0, 22.0], "volume": [100.0, 100.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-12"]),
        ),
    }

    aligned_map, alignment_diag = mod._align_symbol_map_to_market_calendar(
        symbol_map=symbol_map,
        market_env_frame=frame,
    )
    out_map, diag = mod._attach_market_env_feature_frame_to_symbol_map(
        symbol_map=aligned_map,
        market_env_frame=frame,
        probe_feature_names=None,
    )

    active = out_map["active"]
    suspended = out_map["suspended"]
    assert active.index.equals(suspended.index)
    assert active.index.equals(calendar)
    assert float(suspended.loc[pd.Timestamp("2026-01-11"), "close"]) == 20.0
    assert float(suspended.loc[pd.Timestamp("2026-01-11"), "volume"]) == 0.0
    assert bool(suspended.loc[pd.Timestamp("2026-01-11"), "rl_real_trading_bar"]) is False
    assert int(suspended.loc[pd.Timestamp("2026-01-11"), "rl_calendar_stale_days"]) == 1
    assert float(suspended.loc[pd.Timestamp("2026-01-13"), "close"]) == 22.0
    assert float(suspended.loc[pd.Timestamp("2026-01-13"), "volume"]) == 0.0
    assert list(active["market_env_probability_missing_flag"]) == list(suspended["market_env_probability_missing_flag"])
    assert str(alignment_diag["status"]) == "aligned"
    assert "calendar_alignment" not in diag


def test_build_training_market_calendar_frame_is_independent_of_market_env_features(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    calls: list[tuple[str, str]] = []

    class _CalendarService:
        def get_trading_days(self, *, start_date: str, end_date: str) -> SimpleNamespace:
            calls.append((start_date, end_date))
            return SimpleNamespace(
                trading_days=["2026-01-09", "2026-01-12", "2026-01-13"],
                source=SimpleNamespace(value="local_file"),
                cache_hit=False,
                error_message=None,
            )

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: _CalendarService(),
    )
    symbol_map = {
        "active": pd.DataFrame(
            {"close": [10.0, 11.0, 12.0], "volume": [100.0, 100.0, 100.0]},
            index=pd.to_datetime(["2026-01-09", "2026-01-12", "2026-01-13"]),
        ),
        "suspended": pd.DataFrame(
            {"close": [20.0, 22.0], "volume": [100.0, 100.0]},
            index=pd.to_datetime(["2026-01-09", "2026-01-13"]),
        ),
    }

    frame, diag = mod._build_training_market_calendar_frame(symbol_map=symbol_map)
    aligned, alignment_diag = mod._align_symbol_map_to_market_calendar(
        symbol_map=symbol_map,
        market_env_frame=frame,
    )

    assert calls == [("2026-01-09", "2026-01-13")]
    assert str(diag["status"]) == "ready"
    assert list(frame.index) == list(pd.to_datetime(["2026-01-09", "2026-01-12", "2026-01-13"]))
    assert str(alignment_diag["status"]) == "aligned"
    assert aligned["active"].index.equals(aligned["suspended"].index)
    assert float(aligned["suspended"].loc[pd.Timestamp("2026-01-12"), "volume"]) == 0.0


def test_market_calendar_alignment_blocks_symbol_without_calendar_overlap() -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    aligned, diag = mod._align_symbol_map_to_market_calendar(
        symbol_map={
            "in_range": pd.DataFrame(
                {"close": [10.0], "volume": [100.0]},
                index=pd.to_datetime(["2026-01-12"]),
            ),
            "outside": pd.DataFrame(
                {"close": [20.0], "volume": [100.0]},
                index=pd.to_datetime(["2025-12-01"]),
            ),
        },
        market_env_frame=pd.DataFrame(index=pd.to_datetime(["2026-01-12"])),
    )

    assert "outside" in aligned
    assert str(diag["status"]) == "blocked"
    assert str(diag["reason"]) == "symbol_calendar_alignment_incomplete"
    assert int(diag["unaligned_symbol_count"]) == 1


def test_market_calendar_alignment_drops_leading_dates_instead_of_backfilling() -> None:
    from zservices.training import rl_training_runtime_market_env as mod

    frame = pd.DataFrame(
        {"market_env_probability_missing_flag": [0.0, 0.0, 0.0]},
        index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    aligned, diag = mod._align_symbol_map_to_market_calendar(
        symbol_map={
            "late_listing": pd.DataFrame(
                {"close": [7.0, 8.0], "volume": [100.0, 100.0]},
                index=pd.to_datetime(["2026-01-11", "2026-01-12"]),
            )
        },
        market_env_frame=frame,
    )

    out = aligned["late_listing"]
    assert list(out.index) == list(pd.to_datetime(["2026-01-11", "2026-01-12"]))
    assert float(out.iloc[0]["close"]) == 7.0
    assert int(diag["synthetic_rows"]) == 0


def test_training_calendar_preserves_old_history_without_backfilling_late_listing() -> None:
    from share.contracts.model_version_contracts import RL_TRAINING_CALENDAR_VERSION
    from zservices.training import rl_training_runtime_market_env as mod

    days = pd.bdate_range("2026-01-01", periods=53)
    old = pd.DataFrame({"close": [float(i + 10) for i in range(53)], "volume": 100.0}, index=days)
    late = pd.DataFrame(
        {"date": days[20:], "close": [float(i + 20) for i in range(33)], "volume": 100.0},
        index=days[20:],
    ).drop(days[25])
    inputs = {"old": old, "late": late}
    actual, diag = mod._align_symbol_map_to_market_calendar(
        symbol_map=inputs, market_env_frame=pd.DataFrame(index=days), preserve_symbol_history=True,
    )
    assert actual["old"].index.equals(days)
    assert actual["late"].index.equals(days)
    assert actual["late"]["close"].iloc[:20].isna().all()
    assert not actual["late"]["rl_real_trading_bar"].iloc[:20].any()
    assert float(actual["late"].loc[days[25], "close"]) == 24.0
    assert float(actual["late"].loc[days[25], "volume"]) == 0.0
    assert actual["late"].loc[days[25], "date"] == days[25]
    assert diag["alignment_version"] == RL_TRAINING_CALENDAR_VERSION
    again, _ = mod._align_symbol_map_to_market_calendar(
        symbol_map=inputs, market_env_frame=pd.DataFrame(index=days), preserve_symbol_history=True,
    )
    for symbol in actual:
        pd.testing.assert_frame_equal(actual[symbol], again[symbol])
    pd.testing.assert_frame_equal(inputs["late"], late)
    serving, serving_diag = mod._align_symbol_map_to_market_calendar(
        symbol_map=inputs, market_env_frame=pd.DataFrame(index=days),
    )
    assert len(serving["old"]) == 33
    assert serving_diag["alignment_version"] == "market_calendar_ffill_no_backfill_v1"


def test_attach_market_env_feature_frame_to_symbol_map_supports_raw_env_facts_with_breadth(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from share.contracts.market_env_contracts import D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES
    from zservices.training import rl_training_runtime_market_env as mod

    frame = pd.DataFrame(
        {
            "market_env_probability_missing_flag": [0.0, 0.0, 0.0],
            "close": [100.0, 102.0, 101.0],
        },
        index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    breadth_frame = pd.DataFrame(
        {
            "market_breadth_ratio": [0.60, 0.55, 0.58],
            "market_breadth_5d_avg": [0.52, 0.53, 0.54],
            "market_breadth_up_count": [3000, 2800, 2900],
            "market_breadth_down_count": [1800, 2000, 1900],
            "market_breadth_missing_flag": [0.0, 0.0, 0.0],
        },
        index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
    )
    symbol_map = {
        "000001": pd.DataFrame(
            {"close": [1.0, 2.0, 3.0]},
            index=pd.to_datetime(["2026-01-10", "2026-01-11", "2026-01-12"]),
        )
    }
    monkeypatch.setattr(
        mod,
        "_load_raw_breadth_feature_frame",
        lambda: (
            breadth_frame,
            {
                "status": "ready",
                "raw_breadth_rows": 3,
                "raw_breadth_history_dir": "runtime_data/market_breadth_daily_history",
            },
        ),
    )

    out_map, diag = mod._attach_market_env_feature_frame_to_symbol_map(
        symbol_map=symbol_map,
        market_env_frame=frame,
        probe_feature_names=None,
        enable_market_env_raw_facts=True,
        enable_market_env_raw_breadth=True,
    )

    out = out_map["000001"]
    for name in D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES:
        assert name in out.columns
    assert _require_int(diag["injected_feature_count"]) == len(D1_MARKET_ENV_RAW_FACTS_WITH_BREADTH_FEATURE_NAMES)
    assert str(diag["market_env_feature_mode"]) == "raw_env_facts_with_breadth"
    assert str(diag["raw_breadth_history_status"]) == "ready"
    assert float(out["market_breadth_ratio"].iloc[-1]) == 0.58
