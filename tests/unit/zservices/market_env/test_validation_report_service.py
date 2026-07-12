"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service.py
文件名：test_validation_report_service.py
文件职责：
- 验证 MarketEnv 验证闭环报告服务能稳定生成 latest/history；
- 验证多指数分歧、转折点捕获与低置信度统计的核心回归口径。
"""

from __future__ import annotations

from pathlib import Path

import zservices.market_env.validation_report_service as svc


def test_validation_report_service_public_facade_exports_current_contract() -> None:
    expected_exports = {
        "MARKET_ENV_VALIDATION_HISTORY_DIR",
        "MARKET_ENV_VALIDATION_LAST_PATH",
        "MARKET_ENV_VALIDATION_SCHEMA_VERSION",
        "ValidationConfig",
        "build_rl_observation_probability_candidate_export_payload",
        "build_market_env_shadow_training_manifest_payload",
        "build_low_volatility_shadow_candidate_research_payload",
        "generate_market_env_validation_report",
        "write_rl_observation_probability_candidate_export_artifact",
        "write_market_env_shadow_training_manifest_artifact",
        "write_low_volatility_shadow_candidate_research_artifact",
    }

    assert set(svc.__all__) == expected_exports
    for name in expected_exports:
        assert hasattr(svc, name), f"{name} should remain available from validation_report_service"
    assert svc.MARKET_ENV_VALIDATION_SCHEMA_VERSION == "market_env_validation_v1"


def test_generate_market_env_validation_report_no_write_empty_pointer_is_readonly(
    tmp_path: Path,
    monkeypatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    pointer_path = tmp_path / "runtime_data" / "missing_market_env_daily_facts_last.json"

    out = svc.generate_market_env_validation_report(write=False, pointer_path=pointer_path)

    assert out["schema_version"] == "market_env_validation_v1"
    assert out["status"] == "no_data"
    assert out["by_index_symbol"] == {}
    assert out["summary"] == {}
    assert out["recommendations"] == []
    inputs = out["inputs"]
    assert isinstance(inputs, dict)
    assert all(isinstance(key, str) for key in inputs)
    assert inputs["daily_facts_pointer_path"] == str(pointer_path).replace("\\", "/")
    assert "artifacts" not in out
    assert not (tmp_path / "runtime_data" / "market_env_validation_last.json").exists()


def test_index_minute_30m_validation_read_missing_date_stays_readonly_skip() -> None:
    out = svc._build_index_minute_30m_validation_read(as_of_date="")

    assert out == {
        "status": "skipped",
        "reason": "as_of_date_missing",
        "apply_path": "readonly_or_zero_behavior",
        "facts_only": True,
        "no_behavior_change": True,
    }
