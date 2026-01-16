"""
文件路径：tests/unit/zservices/test_trading_plan_generation_fail_fast_no_b1_fallback.py
文件名：test_trading_plan_generation_fail_fast_no_b1_fallback.py
主要功能/职责：回归测试 - C1 fail-fast：当无法从本地 SSOT（snapshot + local OHLCV）导出信号时，
不得退化为“候选分数 => 可交易 signals/orders”，必须输出 no_signals 并记录诊断。
"""

from __future__ import annotations

import json
from pathlib import Path


def test_per_trader_plan_missing_snapshot_does_not_fallback_to_b1_scores(
    tmp_path: Path,
) -> None:
    from zservices.trading.trading_plan_generation_service import (
        TradingPlanGenerationConfig,
        generate_trading_plan_for_date,
    )

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Provide a "candidate_symbols" legacy input without any snapshot paths.
    # Under C1 fail-fast we must NOT convert this into tradable orders.
    plan_inputs = {
        "stable": {
            "as_of_date": "2026-01-08",
            "trader_type": "stable",
            "candidate_pool": {"candidate_symbols": ["000001.SZ", "000002.SZ"]},
        }
    }

    cfg = TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        candidate_ohlcv_lookback_days=30,
        max_orders_per_trader=3,
    )
    generate_trading_plan_for_date(
        as_of_date="2026-01-08",
        trader_types=["stable"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_stable.json"
    assert plan_path.exists()
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    plan = payload.get("trading_plan") or {}
    diag = payload.get("diagnostics") or {}

    assert str(plan.get("status") or "").lower() == "no_signals"
    assert plan.get("orders") == []
    # We keep this lightweight: only require that fail_fast is recorded.
    assert (diag.get("fail_fast") is True) or (
        (diag.get("trader_plan") or {}).get("fail_fast") is True
    )
