"""
文件路径：tests/scripts/test_walk_forward_governance_report.py
文件名：test_walk_forward_governance_report.py
文件职责：验证 walk_forward_governance_report 的核心口径不脑裂（facts-only）：
- 能读取离线评估 history 样本并产出稳定 schema
- 5 档分层（0.1~0.5）是"展示层"，由优势分数 * 质量因子决定（不写生产、不改权重）
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def _write_offline_eval_history_sample(path: Path) -> None:
    payload: dict[str, Any] = {
        "window_end": "2026-02-05",
        "inputs": {"artifact_identity": "formal_official_historical"},
        "results": {},
    }
    for tr in ["stable", "trend", "opportunistic", "explorer"]:
        payload["results"][f"{tr}__25"] = {
            "plan_coverage_ratio": 1.0,
            "universe_drop_ratio": 0.0,
            "candidate": {"metrics": {"success": True, "sharpe_ratio": 1.0, "total_return": 0.10, "max_drawdown": 0.05}},
            "baselines": {"equal_weight": {"metrics": {"success": True, "sharpe_ratio": 0.5, "total_return": 0.05}}},
        }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_walk_forward_governance_report_tier_and_gate(tmp_path: Path) -> None:
    hist = tmp_path / "trading_plan_offline_eval_history"
    hist.mkdir(parents=True, exist_ok=True)
    sample = hist / "2026-02-05_test_trading_plan_offline_eval.json"
    _write_offline_eval_history_sample(sample)

    from tools.diagnostics.walk_forward_governance_report import generate_walk_forward_governance_report

    out = generate_walk_forward_governance_report(offline_eval_history_dir=hist, max_files=5, write=False)
    assert out.get("status") == "ok"

    windows = (out.get("walk_forward") or {}).get("windows") or []
    assert len(windows) == 1
    w0 = windows[0]
    assert (w0.get("quality_gate") or {}).get("would_update_weights") is True

    per_trader = w0.get("per_trader") or {}
    stable = (per_trader.get("stable") or {}).get("quality") or {}
    # advantage_score_01: diff=0.5 => 0.75; quality factor=1 => governance_score_01=0.75 => tier=0.4
    assert abs(float(stable["advantage_score_01"]) - 0.75) < 1e-9
    assert abs(float(stable["governance_score_01"]) - 0.75) < 1e-9
    assert float(stable["display_tier_5"]) == 0.4


def test_walk_forward_governance_report_rejects_retired_global_history() -> None:
    from tools.diagnostics.walk_forward_governance_report import (
        generate_walk_forward_governance_report,
    )

    with pytest.raises(ValueError, match="legacy_global_offline_eval_history_retired"):
        generate_walk_forward_governance_report(
            offline_eval_history_dir=Path("runtime_data/trading_plan_offline_eval_history"),
            write=False,
        )
