"""
文件路径：tests/tools/test_trading_policy_tuning_batch_service.py
文件名：test_trading_policy_tuning_batch_service.py
文件职责：验证 trading_policy_tuning_batch_service 的基础可用性（facts-only）：
- 能在 monkeypatch 下生成 batch_last.json
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def test_trading_policy_tuning_batch_service_main(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_policy_tuning_batch_service as tool

    # Patch runtime outputs
    monkeypatch.setattr(tool, "RUNTIME_DIR", tmp_path)
    monkeypatch.setattr(tool, "OUT_LAST", tmp_path / "trading_policy_tuning_batch_last.json")
    monkeypatch.setattr(tool, "OUT_HIST_DIR", tmp_path / "trading_policy_tuning_batch_history")
    monkeypatch.setattr(tool, "OUT_ONE_DIR", tmp_path / "trading_policy_tuning_one_history")

    # Provide a minimal window_ends file
    wef = tmp_path / "wes.txt"
    wef.write_text("2026-03-02\n", encoding="utf-8")

    # Monkeypatch generator
    import zservices.trading.trading_plan_offline_evaluation_service as svc

    def _fake_report(
        *,
        plan_root: str,
        horizon_trading_days: int,
        window_end: str | None = None,
        write: bool = False,
        tuning: object = None,
    ) -> dict[str, Any]:
        return {
            "status": "ok",
            "summary": "fake",
            "inputs": {"window_start": "2026-01-01"},
            "results": [
                {
                    "candidate": {"cash_shift": 0.0, "turnover_scale": 1.0, "entry_delta_shift": 0.0},
                    "score": 0.01,
                    "metrics_basic": {"total_return": 0.03, "max_drawdown": -0.02, "trade_count": 10},
                    "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.7, "avg_invested_ratio": 0.3}},
                    "turnover_ratio": 1.0,
                }
            ],
            "best": {
                "candidate": {"cash_shift": -0.05, "turnover_scale": 1.2, "entry_delta_shift": -0.03},
                "score": 0.02,
                "metrics_basic": {"total_return": 0.04, "max_drawdown": -0.03, "trade_count": 20},
                "execution_diagnostics": {"cash_utilization": {"avg_cash_ratio": 0.6, "avg_invested_ratio": 0.4}},
                "turnover_ratio": 1.2,
            },
        }

    monkeypatch.setattr(svc, "generate_trading_policy_tuning_report", _fake_report)

    # Run main via argparse simulation
    import sys

    argv0 = sys.argv[:]
    try:
        sys.argv = [
            "trading_policy_tuning_batch_service.py",
            "--plan-root",
            "reports/x",
            "--window-ends-file",
            str(wef),
            "--horizon-trading-days",
            "60",
        ]
        assert tool.main() == 0
        assert tool.OUT_LAST.exists()
        obj = json.loads(tool.OUT_LAST.read_text(encoding="utf-8"))
        assert obj.get("schema_id") == "trading_policy_tuning_batch_v1"
        summ = obj.get("summary") or {}
        assert int(summ.get("n_total") or 0) == 1
    finally:
        sys.argv = argv0

