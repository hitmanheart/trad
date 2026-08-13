"""
文件路径：tests/tools/diagnostics/test_audit_formal_daily_execution.py
文件名：test_audit_formal_daily_execution.py
文件职责：验证正式逐日执行审计的费用与盘中待执行状态契约。
"""

from __future__ import annotations

from tools.diagnostics.audit_formal_daily_execution import (
    _cost,
    _is_pending_market_data_error,
)


def test_cost_requires_plan_bound_values_without_runtime_fallback() -> None:
    plan = {
        "plan_metadata": {
            "cost_model": {
                "model_id": "cn_a_stock_v0",
                "commission": 0.00012,
                "slippage": 0.0002,
            }
        }
    }
    assert _cost(plan) == (0.00012, 0.0002)


def test_pending_market_data_only_applies_to_current_or_future_execution_day(
    monkeypatch,
) -> None:
    class _FrozenDatetime:
        @classmethod
        def now(cls):
            from datetime import datetime, timezone

            return datetime(2026, 8, 13, 13, 0, tzinfo=timezone.utc)

    monkeypatch.setattr(
        "tools.diagnostics.audit_formal_daily_execution.datetime",
        _FrozenDatetime,
    )
    error = "named_seat_execution_open_missing:000651.SZ:2026-08-13"
    assert _is_pending_market_data_error(error=error, execution_date="2026-08-13") is True
    assert _is_pending_market_data_error(error=error, execution_date="2026-08-12") is False
