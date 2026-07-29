"""
文件路径：tests/unit/zservices/trading_plan_generation_rl_serving_switch_tail_tests.py
文件名：trading_plan_generation_rl_serving_switch_tail_tests.py
文件职责：承接交易计划显式 default 目标的尾部回归场景。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.trading.trading_plan_generation_shared import resolve_current_formal_team_plan_path


def test_generate_trading_plan_explicit_default_target_uses_team_semantics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc

    monkeypatch.chdir(tmp_path)
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text(
        json.dumps(
            {
                "candidate_generation_version_id": "cg_demo_v1",
                "stock_selection_by_trader": {
                    "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    class _FakeCoordinator:
        def __init__(self, cfg: object) -> None:
            self.cfg = cfg

        def build_team_signals(self, *args: Any, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
            return {}, {"reason": "team_demo_no_signals", "per_trader": {"stable": {"reason": "ok"}}}

    monkeypatch.setattr(svc, "TeamDecisionCoordinator", _FakeCoordinator)
    monkeypatch.setattr(
        svc,
        "build_trader_signals_from_stock_selection_snapshot",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            AssertionError("显式 default 目标不应走 per-trader RL serving")
        ),
    )

    out_dir = tmp_path / "plans"
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg = svc.TradingPlanGenerationConfig(
        enable_offline_eval_weights=False,
        enable_local_market_data_preflight=False,
    )

    svc.generate_trading_plan_for_date(
        as_of_date="2026-04-03",
        trader_types=["default"],
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs={
            "default": {
                "candidate_pool": {
                    "stock_selection_snapshot_paths": {"runtime_latest": str(snapshot_path)}
                }
            }
        },
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = resolve_current_formal_team_plan_path(out_dir)
    assert plan_path is not None
    assert plan_path.name == "trading_plan_final.json"
    payload = json.loads(plan_path.read_text(encoding="utf-8"))
    assert payload["trading_plan"]["status"] == "no_signals"
    assert "team_demo_no_signals" in str(payload["trading_plan"]["reason"])
    assert "missing_incumbent:default" not in json.dumps(payload, ensure_ascii=False)
