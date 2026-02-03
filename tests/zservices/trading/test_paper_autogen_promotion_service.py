# tests/zservices/trading/test_paper_autogen_promotion_service.py

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd
import pytest


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_paper_autogen_promotion_applies_when_gates_pass(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(
        Path("config/system/paper_autogen_promotion_config.json"),
        {
            "schema_version": 1,
            "enabled": True,
            "min_traders_with_autogen_preview": 3,
            "min_ret_improve": 0.0,
            "min_fitness_improve": 0.0,
            "mode": "per_trader",
            "apply_overrides": True,
        },
    )

    _write_json(
        Path("runtime_data/promotion_evidence_last.json"),
        {
            "run_id": "promotion_evidence_stub",
            "generated_at": "2026-01-01T00:00:00Z",
            "inputs": {"offline_eval_window_end": "2026-01-23"},
            "autogen_preview_recommendation": {
                "status": "pending_review",
                "decision": "propose_promote_autogen_preview",
                "reason": "autogen_preview_outperforms_default_on_average",
                "profitability_gate_status": "pass",
                "execution_sanity_status": "pass",
                "blockers": [],
                "min_traders_with_autogen_preview": 3,
                "traders_with_autogen_preview": 3,
            },
            "rows": [
                {
                    "trader_type": "stable",
                    "autogen_preview_minus_cand_ret": 0.01,
                    "autogen_preview_minus_cand_fitness": 0.01,
                    "reason": "",
                },
                {
                    "trader_type": "trend",
                    "autogen_preview_minus_cand_ret": 0.02,
                    "autogen_preview_minus_cand_fitness": 0.01,
                    "reason": "",
                },
                {
                    "trader_type": "opportunistic",
                    "autogen_preview_minus_cand_ret": 0.005,
                    "autogen_preview_minus_cand_fitness": 0.001,
                    "reason": "",
                },
            ],
        },
    )

    _write_json(
        Path("runtime_data/autogen_champions_last.json"),
        {
            "status": "success",
            "generated_at": "2026-01-01T00:00:00Z",
            "run_id": "autogen_stub",
            "is_stub": False,
            "champions_by_trader_type": {
                "stable": {"strategy_id": "s1", "parameters_summary": {"position_size": 0.1}},
                "trend": {"strategy_id": "t1", "parameters_summary": {"position_size": 0.1}},
                "opportunistic": {"strategy_id": "o1", "parameters_summary": {"position_size": 0.1}},
            },
        },
    )

    # Step-2 强流程：paper autogen promotion 依赖 promotion_evidence autogen preview 的独立 ack item。
    _write_json(
        Path("runtime_data/manual_review_ack.json"),
        {
            "version": 1,
            "ack": {
                "promotion_evidence:autogen_preview:promotion_evidence_stub": {"ack_at": "2026-02-03T00:00:00+00:00", "note": "ok"},
            },
        },
    )

    from zservices.trading.paper_autogen_promotion_service import (
        ACTIVE_OVERRIDE_PATH,
        STATE_LAST_PATH,
        maybe_apply_paper_autogen_promotion,
    )

    out = maybe_apply_paper_autogen_promotion(write=True)
    assert out["decision"] == "applied"
    assert Path(STATE_LAST_PATH).exists()
    assert Path(ACTIVE_OVERRIDE_PATH).exists()
    active = json.loads(Path(ACTIVE_OVERRIDE_PATH).read_text(encoding="utf-8"))
    assert active.get("enabled") is True
    overrides = active.get("overrides")
    assert isinstance(overrides, dict)
    assert set(overrides.keys()) == {"stable", "trend", "opportunistic"}


def test_paper_autogen_promotion_skips_when_evidence_not_recommending(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    _write_json(Path("config/system/paper_autogen_promotion_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/promotion_evidence_last.json"),
        {
            "run_id": "promotion_evidence_stub",
            "inputs": {"offline_eval_window_end": "2026-01-23"},
            "autogen_preview_recommendation": {
                "status": "pending_review",
                "decision": "propose_keep_default",
                "profitability_gate_status": "pass",
                "execution_sanity_status": "pass",
                "blockers": [],
            },
        },
    )

    from zservices.trading.paper_autogen_promotion_service import maybe_apply_paper_autogen_promotion

    out = maybe_apply_paper_autogen_promotion(write=False)
    assert out["decision"] == "no_action"
    assert out["reason"] == "evidence_not_recommending_promote"


def test_paper_autogen_promotion_requires_manual_ack(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """无 ack 时应进入 pending_review，且不写入 paper_active/trader_model_overrides.json。"""

    monkeypatch.chdir(tmp_path)
    _write_json(Path("config/system/paper_autogen_promotion_config.json"), {"enabled": True})
    _write_json(
        Path("runtime_data/promotion_evidence_last.json"),
        {
            "run_id": "promotion_evidence_stub",
            "inputs": {"offline_eval_window_end": "2026-01-23"},
            "autogen_preview_recommendation": {
                "status": "pending_review",
                "decision": "propose_promote_autogen_preview",
                "profitability_gate_status": "pass",
                "execution_sanity_status": "pass",
                "blockers": [],
                "min_traders_with_autogen_preview": 1,
                "traders_with_autogen_preview": 1,
            },
            "rows": [{"trader_type": "stable", "autogen_preview_minus_cand_ret": 0.01, "reason": ""}],
        },
    )
    _write_json(
        Path("runtime_data/autogen_champions_last.json"),
        {
            "status": "success",
            "generated_at": "2026-01-01T00:00:00Z",
            "run_id": "autogen_stub",
            "is_stub": False,
            "champions_by_trader_type": {"stable": {"strategy_id": "s1", "parameters_summary": {"position_size": 0.1}}},
        },
    )

    from zservices.trading.paper_autogen_promotion_service import ACTIVE_OVERRIDE_PATH, maybe_apply_paper_autogen_promotion

    out = maybe_apply_paper_autogen_promotion(write=True)
    assert out["status"] == "pending_review"
    assert out["decision"] == "awaiting_manual_ack"
    assert Path(ACTIVE_OVERRIDE_PATH).exists() is False


def test_trader_signals_use_paper_autogen_override_when_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    # Enable paper override for stable trader.
    _write_json(
        Path("runtime_data/paper_active/trader_model_overrides.json"),
        {
            "schema_version": 1,
            "enabled": True,
            "mode": "autogen_champion_override",
            "overrides": {
                "stable": {
                    "source": "autogen_champion",
                    "strategy_id": "autogen:stable",
                    "parameters_summary": {"dummy": 1},
                }
            },
        },
    )

    # Patch GeneratedStrategy to avoid depending on real indicator classes in unit test.
    from zservices.autogen import generated_strategy as gs

    def _fake_generate_signals(self: Any, *args: Any, **kwargs: Any) -> dict[str, float]:
        _ = (self, args, kwargs)
        return {"000001.SZ": 0.5}

    monkeypatch.setattr(gs.GeneratedStrategy, "generate_signals", _fake_generate_signals, raising=True)

    class _DM:
        def get_stock_data(
            self,
            symbol: str,
            start_date: str,
            end_date: str,
            with_indicators: bool = False,
        ) -> pd.DataFrame:
            _ = (start_date, end_date, with_indicators)
            return pd.DataFrame(
                [{"trade_date": "2026-01-23", "symbol": symbol, "close": 10.0, "open": 10.0, "high": 10.0, "low": 10.0, "volume": 1.0}]
            )

    from zservices.trading.trading_plan_generation_service import (
        TradingPlanGenerationConfig,
        _build_trader_signals_from_stock_selection_snapshot,
    )

    snapshot = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["000001.SZ"], "scores": [1.0]},
        }
    }
    sigs, diag = _build_trader_signals_from_stock_selection_snapshot(
        snapshot,
        trader_type="stable",
        as_of_date="2026-01-23",
        cfg=TradingPlanGenerationConfig(),
        data_manager=_DM(),
        history_cache={},
    )
    assert "000001.SZ" in sigs
    assert sigs["000001.SZ"].get("signal_source") == "autogen_champion_override"
    assert sigs["000001.SZ"].get("strategy_id") == "autogen:stable"
    assert str(diag.get("reason") or "") == "ok"
