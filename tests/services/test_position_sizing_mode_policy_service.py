"""
文件路径：tests/services/test_position_sizing_mode_policy_service.py
文件名：test_position_sizing_mode_policy_service.py
文件职责：验证 position_sizing_mode_policy_service 的契约稳定（facts-only）：
- 能从 compare_batch_last.json 生成 policy SSOT
- 选择逻辑符合"净收益最大化 + 回撤不变差"的默认目标
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_mode_policy_defaults_follow_unified_governance_contract() -> None:
    import zservices.trading.position_sizing_mode_policy_service as svc

    defaults = svc.get_position_sizing_mode_policy_defaults()

    assert defaults["mode_a"] == "kelly_cap_only"
    assert defaults["mode_b"] == "bayes_kelly"
    assert defaults["min_valid_windows"] == 8
    assert defaults["min_delta_total_return"] == 0.001
    assert defaults["max_drawdown_worsen_allowed"] == 0.0025
    assert defaults["max_age_days"] == 21


def test_mode_policy_selects_mode_a_when_mode_b_loses_return(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.position_sizing_mode_policy_service as svc

    monkeypatch.setattr(svc, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "position_sizing_mode_policy_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "position_sizing_mode_policy_history")

    batch = {
        "schema_version": 1,
        "generated_at": "2026-03-03T00:00:00Z",
        "status": "ok",
        "inputs": {"window_ends": ["2026-03-02", "2026-02-27"]},
        "items": [
            {"window_end": "2026-03-02", "status": "ok", "delta_total_return": -0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -3},
            {"window_end": "2026-02-27", "status": "ok", "delta_total_return": -0.02, "delta_max_drawdown": 0.02, "delta_trade_count": -2},
        ],
    }
    (tmp_path / "position_sizing_mode_offline_compare_batch_last.json").write_text(
        json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    out = svc.generate_position_sizing_mode_policy_report(
        compare_batch_last_path=str(tmp_path / "position_sizing_mode_offline_compare_batch_last.json"),
        as_of_date="2026-03-03",
        write=True,
    )
    assert out.get("status") in {"ok", "partial_error"}
    assert (tmp_path / "position_sizing_mode_policy_last.json").exists()
    obj = json.loads((tmp_path / "position_sizing_mode_policy_last.json").read_text(encoding="utf-8"))
    assert obj.get("schema_id") == "position_sizing_mode_policy_v1"
    assert obj.get("facts_only") is True
    assert obj.get("usage_contract", {}).get("result_usage_scope") == "position_sizing_mode_auto_policy_only"
    assert (
        ((obj.get("usage_contract") or {}).get("source_compare_usage_contract") or {}).get("result_usage_scope")
        == "historical_attribution_only"
    )
    assert obj.get("decision", {}).get("mode_selected") == "kelly_cap_only"


def test_mode_policy_rejects_compare_batch_mode_mismatch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.position_sizing_mode_policy_service as svc

    monkeypatch.setattr(svc, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "position_sizing_mode_policy_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "position_sizing_mode_policy_history")

    batch = {
        "schema_version": 1,
        "status": "ok",
        "inputs": {
            "mode_a": "bayes_kelly",
            "mode_b": "bayes_kelly_sizing_overlay_v0",
        },
        "items": [
            {"window_end": "2026-03-02", "status": "ok", "delta_total_return": 0.10, "delta_max_drawdown": 0.10, "delta_trade_count": -1},
        ],
    }
    batch_path = tmp_path / "position_sizing_mode_offline_compare_batch_last.json"
    batch_path.write_text(json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    out = svc.generate_position_sizing_mode_policy_report(
        compare_batch_last_path=str(batch_path),
        mode_a="kelly_cap_only",
        mode_b="bayes_kelly",
        as_of_date="2026-03-03",
        write=True,
    )

    assert out["status"] == "partial_error"
    assert out["diagnostics"]["reason"] == "compare_batch_mode_mismatch"
    assert out["diagnostics"]["ready_for_governed_enforce"] is False
    assert out["decision"]["mode_selected"] == "kelly_cap_only"


def test_mode_policy_can_select_mode_b_when_it_beats_return_and_drawdown_ok(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.position_sizing_mode_policy_service as svc

    monkeypatch.setattr(svc, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "position_sizing_mode_policy_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "position_sizing_mode_policy_history")

    batch = {
        "schema_version": 1,
        "generated_at": "2026-03-03T00:00:00Z",
        "status": "ok",
        "inputs": {"window_ends": ["2026-03-02"]},
        "items": [
            {"window_end": "2026-03-02", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.0, "delta_trade_count": 0},
            {"window_end": "2026-02-27", "status": "ok", "delta_total_return": 0.02, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-02-20", "status": "ok", "delta_total_return": 0.00, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-02-13", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-02-06", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-01-30", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-01-23", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
            {"window_end": "2026-01-16", "status": "ok", "delta_total_return": 0.01, "delta_max_drawdown": 0.01, "delta_trade_count": -1},
        ],
    }
    (tmp_path / "position_sizing_mode_offline_compare_batch_last.json").write_text(
        json.dumps(batch, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    out = svc.generate_position_sizing_mode_policy_report(
        compare_batch_last_path=str(tmp_path / "position_sizing_mode_offline_compare_batch_last.json"),
        as_of_date="2026-03-03",
        min_valid_windows=8,
        write=False,
    )
    assert out.get("decision", {}).get("mode_selected") == "bayes_kelly"
