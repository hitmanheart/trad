"""
文件路径：tests/tools/test_check_position_sizing_auto_once.py
文件名：test_check_position_sizing_auto_once.py
文件职责：验证 PositionSizing auto 一次性检查工具的输出根护栏，避免诊断计划误写正式计划或账本目录。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

import tools.checks.check_position_sizing_auto_once as tool


def _raise_if_called(**_: Any) -> None:
    raise AssertionError("must reject before plan generation")


def test_rejects_formal_trading_plan_out_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot = tmp_path / "runtime_data/stock_selection_history/2026-03-06_stock_selection_by_trader.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tool, "generate_trading_plan_for_date", _raise_if_called)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_position_sizing_auto_once.py",
            "--as-of-date",
            "2026-03-06",
            "--selection-snapshot-path",
            str(snapshot),
            "--out-root",
            "reports/trader_plans",
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        tool.main()

    assert "position_sizing_auto_check_out_root_points_to_formal_root" in str(exc_info.value)
    assert "protected_root=formal_trading_plan_root" in str(exc_info.value)
    assert not (tmp_path / "reports/trader_plans").exists()


def test_rejects_formal_accounting_out_root_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot = tmp_path / "runtime_data/stock_selection_history/2026-03-06_stock_selection_by_trader.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(tool, "generate_trading_plan_for_date", _raise_if_called)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_position_sizing_auto_once.py",
            "--as-of-date",
            "2026-03-06",
            "--selection-snapshot-path",
            str(snapshot),
            "--out-root",
            "runtime_data/accounting/verify_position_sizing_auto",
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        tool.main()

    assert "position_sizing_auto_check_out_root_points_to_formal_root" in str(exc_info.value)
    assert "protected_root=formal_accounting_root" in str(exc_info.value)
    assert not (tmp_path / "runtime_data/accounting/verify_position_sizing_auto").exists()


def test_allows_default_isolated_out_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    snapshot = tmp_path / "runtime_data/stock_selection_history/2026-03-06_stock_selection_by_trader.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text("{}", encoding="utf-8")

    def _fake_generate(**kwargs: Any) -> None:
        out_dir = tmp_path / str(kwargs["output_dir"])
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trading_plan_default.json").write_text(
            json.dumps(
                {
                    "diagnostics": {
                        "position_sizing": {
                            "mode_requested": "auto",
                            "mode_effective": "bayes_kelly",
                            "apply_mode_effective": "enforce",
                            "status": "success",
                            "inputs": {
                                "mode_policy_status": "success",
                                "mode_policy_mode_selected": "bayes_kelly",
                                "mode_policy_reason": "test",
                            },
                        }
                    },
                    "signals": [],
                    "trading_plan": {"status": "ok"},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    monkeypatch.setattr(tool, "generate_trading_plan_for_date", _fake_generate)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_position_sizing_auto_once.py",
            "--as-of-date",
            "2026-03-06",
            "--selection-snapshot-path",
            str(snapshot),
        ],
    )

    assert tool.main() == 0

    summary_path = tmp_path / "reports/verify_position_sizing_auto/2026-03-06/verify_position_sizing_auto_last.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["position_sizing"]["mode_requested"] == "auto"
    assert summary["position_sizing"]["mode_effective"] == "bayes_kelly"
