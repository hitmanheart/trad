"""
文件路径：tests/unit/tools/test_build_sector_env_validation.py
文件名：test_build_sector_env_validation.py
文件职责：验证 SectorEnv facts-only 诊断摘要的动态 JSON 收窄与排序行为。
"""

from typing import cast

from tools.diagnostics.build_sector_env_validation import _safe_float, _short


def test_safe_float_accepts_numeric_values_and_defaults_for_invalid_values() -> None:
    assert _safe_float(1) == 1.0
    assert _safe_float("2.5") == 2.5
    assert _safe_float("invalid", default=-1.0) == -1.0
    assert _safe_float(None) == 0.0


def test_short_sorts_top_features_without_changing_summary_shape() -> None:
    payload = {
        "status": "ok",
        "run_id": "run-1",
        "summary": {"summary_rows": 2},
        "feature_checks": {
            "weak": {"status": "ok", "signal_strength": "0.1"},
            "strong": {"status": "ok", "signal_strength": -0.8},
            "ignored": {"status": "invalid_data", "signal_strength": 10},
        },
        "resonance_shadow_summary": {},
        "recommendations": [],
        "artifacts": {},
    }

    result = _short(cast(dict[str, object], payload))

    assert result["status"] == "ok"
    summary = result["summary"]
    assert isinstance(summary, dict)
    assert summary["summary_rows"] == 2
    assert "claim_boundary" in summary
    top_feature_checks = cast(list[dict[str, object]], result["top_feature_checks"])
    assert [row["feature_name"] for row in top_feature_checks] == ["strong", "weak"]
