"""
文件路径：tests/unit/zservices/test_trading_plan_offline_eval_cost_model.py
文件名：test_trading_plan_offline_eval_cost_model.py
主要功能/职责：回归测试：离线评估报告的成本口径必须优先复用 trading_plan 的 cost_model（避免线上/评估脑裂）。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path


def test_offline_eval_cost_model_prefers_plan_metadata(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as m

    plan_root = tmp_path / "plans"
    day = date(2026, 1, 8)
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)

    (day_dir / "trading_plan_default.json").write_text(
        json.dumps(
            {
                "plan_metadata": {
                    "as_of_date": day.isoformat(),
                    "trader_type": "default",
                    "generator_id": "test",
                    "cost_model": {
                        "model_id": "cn_a_stock_v0",
                        "commission": 0.00012,
                        "slippage": 0.00034,
                    },
                },
                "signals": [],
                "trading_plan": {"orders": [], "status": "no_signals"},
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    cost = m._resolve_cost_model_for_report(
        plan_root=plan_root,
        window_end_day=day,
        commission=None,
        slippage=None,
    )
    assert abs(float(cost.commission) - 0.00012) < 1e-12
    assert abs(float(cost.slippage) - 0.00034) < 1e-12
    assert cost.model_id == "cn_a_stock_v0"
    assert cost.source == "plan_metadata.cost_model"


def test_offline_eval_cost_model_prefers_explicit_args(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as m

    plan_root = tmp_path / "plans"
    day = date(2026, 1, 8)
    (plan_root / day.isoformat()).mkdir(parents=True, exist_ok=True)

    cost = m._resolve_cost_model_for_report(
        plan_root=plan_root,
        window_end_day=day,
        commission=0.00001,
        slippage=0.00002,
    )
    assert abs(float(cost.commission) - 0.00001) < 1e-12
    assert abs(float(cost.slippage) - 0.00002) < 1e-12
    assert cost.model_id == "unavailable"
    assert cost.source == "explicit_args"


def test_offline_eval_cost_model_marks_legacy_numeric_metadata_unavailable(tmp_path: Path) -> None:
    from zservices.trading import trading_plan_offline_evaluation_service as m

    plan_root = tmp_path / "plans"
    day = date(2026, 1, 8)
    day_dir = plan_root / day.isoformat()
    day_dir.mkdir(parents=True, exist_ok=True)
    (day_dir / "trading_plan_default.json").write_text(
        json.dumps({"plan_metadata": {"cost_model": {"commission": 0.00012, "slippage": 0.00034}}}),
        encoding="utf-8",
    )

    cost = m._resolve_cost_model_for_report(
        plan_root=plan_root,
        window_end_day=day,
        commission=None,
        slippage=None,
    )
    assert cost.model_id == "unavailable"
    assert cost.source == "plan_metadata.cost_model_without_id"
    assert cost.commission == 0.00012
    assert cost.slippage == 0.00034
