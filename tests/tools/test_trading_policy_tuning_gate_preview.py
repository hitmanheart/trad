"""
文件路径：tests/tools/test_trading_policy_tuning_gate_preview.py
文件名：test_trading_policy_tuning_gate_preview.py
文件职责：验证 trading_policy_tuning_gate_preview 的契约稳定（facts-only, monitoring-only）：
- 能从 tuning_last + rootcause_last 生成 gate preview SSOT
- 输出含决策字段（推荐下一步动作）
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def test_generate_trading_policy_tuning_gate_preview_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import tools.diagnostics.trading_policy_tuning_gate_preview as mod

    # Patch outputs to tmp
    monkeypatch.setattr(mod, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(mod, "OUT_LAST", tmp_path / "trading_policy_tuning_gate_preview_last.json")
    monkeypatch.setattr(mod, "OUT_HIST_DIR", tmp_path / "trading_policy_tuning_gate_preview_history")

    # Provide tuning_last
    tuning = {
        "status": "ok",
        "window_end": "2026-03-04",
        "summary": "trading_policy_tuning: window_end=2026-03-04, candidates=2",
        "results": [
            {
                "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
                "score": 0.01,
                "metrics_basic": {"total_return": 0.03, "max_drawdown": -0.02, "trade_count": 10},
                "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.70, "avg_invested_ratio": 0.30}},
            },
            {
                "candidate": {"cash_shift": 0.05, "turnover_scale": 0.8, "entry_delta_shift": 0.0},
                "score": 0.02,
                "metrics_basic": {"total_return": 0.031, "max_drawdown": -0.021, "trade_count": 11},
                "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.75, "avg_invested_ratio": 0.25}},
            },
        ],
        "best": {
            "candidate": {"cash_shift": 0.05, "turnover_scale": 0.8, "entry_delta_shift": 0.0},
            "score": 0.02,
            "metrics_basic": {"total_return": 0.031, "max_drawdown": -0.021, "trade_count": 11},
            "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.75, "avg_invested_ratio": 0.25}},
        },
        "facts_only": True,
    }
    (tmp_path / "trading_policy_tuning_last.json").write_text(
        json.dumps(tuning, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Provide rootcause_last (low exposure)
    rootcause = {
        "summary": {"main_bottleneck_guess": "trading_policy_cash_throttle", "key_numbers": {"policy_ratio_after_over_before_p50_b": 0.16}},
        "facts_only": True,
    }
    (tmp_path / "position_sizing_rootcause_last.json").write_text(
        json.dumps(rootcause, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    out = mod.generate_trading_policy_tuning_gate_preview_report(
        tuning_last_path=str(tmp_path / "trading_policy_tuning_last.json"),
        rootcause_last_path=str(tmp_path / "position_sizing_rootcause_last.json"),
        write=True,
    )
    assert out.get("schema_id") == "trading_policy_tuning_gate_preview_v1"
    assert out.get("facts_only") is True
    assert out.get("monitoring_only") is True
    assert (tmp_path / "trading_policy_tuning_gate_preview_last.json").exists()
    decision_raw = out.get("decision")
    dec: dict[str, Any] = decision_raw if isinstance(decision_raw, dict) else {}
    assert str(dec.get("recommended_next_action") or "") in {
        "expand_tuning_search_space_for_profit",
        "paper_apply_best_candidate_then_recheck",
    }
