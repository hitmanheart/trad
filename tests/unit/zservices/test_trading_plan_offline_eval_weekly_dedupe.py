"""
文件路径：tests/unit/zservices/test_trading_plan_offline_eval_weekly_dedupe.py
文件名：test_trading_plan_offline_eval_weekly_dedupe.py
主要功能/职责：回归保护：周度离线评估必须按 unique window_end 积累证据；同一 window_end 默认跳过，避免“重跑刷周数”。
"""

from __future__ import annotations

import json
from pathlib import Path


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_should_generate_new_offline_eval_no_plan_days(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans")
    assert out["facts_only"] is True
    assert out["should_generate"] is False
    assert out["reason"] == "no_plan_days"


def test_should_generate_new_offline_eval_skip_same_window_end(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports" / "trader_plans" / "2026-01-10").mkdir(parents=True, exist_ok=True)
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans", offline_eval_last_path=tmp_path / OUT_LAST)
    assert out["facts_only"] is True
    assert out["should_generate"] is False
    assert out["reason"] == "window_end_already_evaluated"


def test_should_generate_new_offline_eval_generate_when_new_window_end(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports" / "trader_plans" / "2026-01-10").mkdir(parents=True, exist_ok=True)
    (tmp_path / "reports" / "trader_plans" / "2026-01-11").mkdir(parents=True, exist_ok=True)
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(plan_root="reports/trader_plans", offline_eval_last_path=tmp_path / OUT_LAST)
    assert out["should_generate"] is True
    assert out["reason"] == "new_window_end_available"
    assert out["latest_plan_window_end"] == "2026-01-11"


def test_should_generate_new_offline_eval_force_rerun(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.trading_plan_offline_evaluation_service import (
        OUT_LAST,
        should_generate_new_offline_eval,
    )

    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports" / "trader_plans" / "2026-01-10").mkdir(parents=True, exist_ok=True)
    _write_json(tmp_path / OUT_LAST, {"window_end": "2026-01-10"})

    out = should_generate_new_offline_eval(
        plan_root="reports/trader_plans",
        offline_eval_last_path=tmp_path / OUT_LAST,
        force_rerun=True,
    )
    assert out["should_generate"] is True
    assert out["reason"] == "force_rerun"
