"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service.py
文件名：test_validation_report_service.py
文件职责：
- 验证 MarketEnv 验证闭环报告服务能稳定生成 latest/history；
- 验证多指数分歧、转折点捕获与低置信度统计的核心回归口径。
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
            "market_environment": envs,
            "market_trend_direction": trend_dirs,
            "market_env_confidence": confidence,
        }
    )
    out_dir = root / "runtime_data" / "market_env_daily_facts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"market_env_daily_facts__{symbol}__demo.csv"
    frame.to_csv(out_path, index=False, encoding="utf-8")
    return str(out_path).replace("\\", "/")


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


def test_generate_market_env_validation_report_writes_artifacts_and_summary(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    _build_index_daily("000905.SH", tmp_path, turn_offset=3.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="base")
    facts_905 = _build_facts_csv("000905.SH", tmp_path, variant="divergent")
    _write_pointer(tmp_path, {"000300.SH": facts_300, "000905.SH": facts_905})

    out = svc.generate_market_env_validation_report(write=True)

    assert out.get("status") == "ok"
    summary = out.get("summary") or {}
    assert summary.get("index_count_ready") == 2
    assert summary.get("semantic_agreement_rate_mean") is not None
    assert summary.get("turn_capture_rate_mean") is not None
    assert summary.get("low_confidence_harmful_rate_mean") is not None
    assert summary.get("low_confidence_turn_overlap_rate_mean") is None
    assert summary.get("low_confidence_proxy_mismatch_rate_mean") is None
    assert summary.get("calibrated_low_confidence_rate_mean") is not None
    assert summary.get("confidence_ece_proxy_mean") is not None
    assert summary.get("confidence_overconfidence_rate_mean") is not None
    assert summary.get("confidence_underconfidence_rate_mean") is not None
    feature_contract = (out.get("inputs") or {}).get("feature_contract") or {}
    assert feature_contract.get("feature_profile") == "index_core_v2"
    assert feature_contract.get("model_feature_count") == 12
    assert feature_contract.get("feature_source_version") == "market_env_daily_facts_model_features_v1"
    assert out.get("artifacts")
    assert (tmp_path / "runtime_data" / "market_env_validation_last.json").exists()
    history_dir = tmp_path / "runtime_data" / "market_env_validation_history"
    assert any(history_dir.glob("*_market_env_validation.json"))

    report_300 = (out.get("by_index_symbol") or {}).get("000300.SH") or {}
    assert (report_300.get("turning_points") or {}).get("actual_count", 0) >= 1
    assert (report_300.get("low_confidence") or {}).get("rate") is not None
    confidence_summary = report_300.get("confidence_summary") or {}
    assert confidence_summary.get("threshold") == 0.35
    assert confidence_summary.get("p50") is not None
    confidence_calibration = report_300.get("confidence_calibration") or {}
    assert confidence_calibration.get("target_definition") == "semantic_match_or_turn_overlap"
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert isinstance(confidence_calibration.get("bins"), list)
    low_confidence = report_300.get("low_confidence") or {}
    assert "harmful_rate" in low_confidence
    assert "harmful_share_within_low_confidence" in low_confidence
    symbol_contract = report_300.get("feature_contract") or {}
    assert symbol_contract.get("feature_profile") == "index_core_v2"
    assert symbol_contract.get("model_feature_count") == 12
    assert isinstance(symbol_contract.get("feature_names"), list)
    assert symbol_contract.get("feature_columns_ready") is False

    divergence = out.get("multi_index_divergence") or {}
    assert divergence.get("status") == "ok"
    assert divergence.get("daily_divergence_rate_mean") is not None


def test_generate_market_env_validation_report_handles_single_index_mode(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000001.SH", tmp_path, turn_offset=1.0)
    facts_001 = _build_facts_csv("000001.SH", tmp_path, variant="base")
    _write_pointer(tmp_path, {"000001.SH": facts_001})

    out = svc.generate_market_env_validation_report(index_symbols=["000001.SH"], write=False)

    assert out.get("status") == "ok"
    divergence = out.get("multi_index_divergence") or {}
    assert divergence.get("status") == "not_enough_indices"
    report = (out.get("by_index_symbol") or {}).get("000001.SH") or {}
    assert report.get("status") == "ok"
    assert (report.get("semantic_proxy") or {}).get("agreement_rate") is not None


def test_generate_market_env_validation_report_reads_custom_pointer_path(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000001.SH", tmp_path, turn_offset=1.0)
    facts_001 = _build_facts_csv("000001.SH", tmp_path, variant="base")
    _write_pointer(tmp_path, {"000001.SH": facts_001}, feature_profile="index_core_v4", feature_count=19)
    default_pointer = tmp_path / "runtime_data" / "market_env_daily_facts_last.json"
    custom_pointer = tmp_path / "runtime_data" / "test" / "market_env_daily_facts_last__v5.json"
    custom_pointer.parent.mkdir(parents=True, exist_ok=True)
    custom_pointer.write_text(default_pointer.read_text(encoding="utf-8"), encoding="utf-8")
    default_pointer.write_text(json.dumps({"status": "ready", "files_by_index_symbol": {}}, ensure_ascii=False), encoding="utf-8")

    out = svc.generate_market_env_validation_report(
        index_symbols=["000001.SH"],
        write=False,
        pointer_path=custom_pointer,
    )

    assert out.get("status") == "ok"
    inputs = out.get("inputs") or {}
    assert inputs.get("daily_facts_pointer_path") == str(custom_pointer).replace("\\", "/")
    feature_contract = inputs.get("feature_contract") or {}
    assert feature_contract.get("feature_profile") == "index_core_v4"


def test_generate_market_env_validation_report_exposes_harmful_low_confidence_rate(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="low_conf_mixed")
    _write_pointer(tmp_path, {"000300.SH": facts_300})

    out = svc.generate_market_env_validation_report(index_symbols=["000300.SH"], write=False)

    report_300 = (out.get("by_index_symbol") or {}).get("000300.SH") or {}
    low_conf = report_300.get("low_confidence") or {}
    summary = out.get("summary") or {}
    confidence_calibration = report_300.get("confidence_calibration") or {}

    assert low_conf.get("rate") is not None
    assert low_conf.get("harmful_rate") is not None
    assert low_conf.get("harmful_share_within_low_confidence") is not None
    assert low_conf.get("turn_overlap_rate") is not None
    assert confidence_calibration.get("ece_proxy") is not None
    assert confidence_calibration.get("calibrated_low_confidence_rate") is not None
    assert float(low_conf.get("harmful_rate") or 0.0) <= float(low_conf.get("rate") or 0.0)
    assert float(summary.get("low_confidence_harmful_rate_mean") or 0.0) <= float(
        summary.get("low_confidence_rate_mean") or 0.0
    )
    assert float(summary.get("confidence_ece_proxy_mean") or 0.0) >= 0.0


def test_generate_market_env_validation_report_avoids_stale_v4_feature_advice(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    _build_index_daily("000300.SH", tmp_path, turn_offset=0.0)
    facts_300 = _build_facts_csv("000300.SH", tmp_path, variant="base")
    _write_pointer(
        tmp_path,
        {"000300.SH": facts_300},
        feature_profile="index_core_v4",
        feature_count=19,
    )

    out = svc.generate_market_env_validation_report(
        index_symbols=["000300.SH"],
        write=False,
        config=svc.ValidationConfig(
            recommendation_semantic_agreement_floor=1.0,
            recommendation_turn_capture_floor=1.0,
        ),
    )

    recommendations = out.get("recommendations") or []
    assert recommendations
    joined_reasons = " ".join(str(item.get("reason") or "") for item in recommendations)
    assert "环境持续天数 / 最近切换距离 / RSI 5 日变化" not in joined_reasons
    assert "标签映射" in joined_reasons or "低置信度口径" in joined_reasons


def test_load_index_daily_frame_drops_invalid_ohlcv_rows(tmp_path: Path, monkeypatch) -> None:
    import zservices.market_env.validation_report_service as svc

    monkeypatch.chdir(tmp_path)
    out_dir = tmp_path / "trad_data" / "unified" / "raw" / "index" / "daily"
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
    ).to_csv(out_dir / "000300.SH_daily.csv", index=False, encoding="utf-8")

    frame = svc._load_index_daily_frame("000300.SH")

    assert frame["trade_date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-01-02", "2025-01-03"]
    assert np.isfinite(frame[["open", "high", "low", "close", "volume"]].to_numpy(dtype=float)).all()
