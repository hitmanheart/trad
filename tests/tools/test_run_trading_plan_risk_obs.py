"""
文件路径：tests/tools/test_run_trading_plan_risk_obs.py
文件名：test_run_trading_plan_risk_obs.py
文件职责：验证交易计划风险观察工具的输出根护栏，避免诊断计划误写正式计划或官方账本目录。
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

import tools.checks.run_trading_plan_risk_obs as tool


def test_rejects_formal_trading_plan_out_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trading_plan_risk_obs.py",
            "--out-root",
            "reports/trader_plans",
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        tool.main()

    assert "trading_plan_risk_obs_out_root_points_to_formal_root" in str(exc_info.value)
    assert "protected_root=formal_trading_plan_root" in str(exc_info.value)
    assert not (tmp_path / "reports/trader_plans").exists()


def test_rejects_formal_accounting_out_root_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "run_trading_plan_risk_obs.py",
            "--out-root",
            "runtime_data/accounting/risk_obs",
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        tool.main()

    assert "trading_plan_risk_obs_out_root_points_to_formal_root" in str(exc_info.value)
    assert "protected_root=formal_accounting_root" in str(exc_info.value)
    assert not (tmp_path / "runtime_data/accounting/risk_obs").exists()
