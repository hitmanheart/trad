"""
文件路径：tests/zservices/trading/test_trading_policy_chain_evidence_service.py
文件名：test_trading_policy_chain_evidence_service.py
文件职责：覆盖 TradingPolicy 链路证据 SSOT 的最小语义（facts-only、可写盘、缺失不崩）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest


def _write_json(p: Path, obj: dict[str, Any]) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_trading_policy_chain_evidence_missing_inputs_does_not_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    from zservices.trading.trading_policy_chain_evidence_service import (
        OUT_LAST,
        generate_trading_policy_chain_evidence_report,
    )

    rep = generate_trading_policy_chain_evidence_report(
        offline_eval_path=tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json",
        write=True,
    )
    assert rep.get("facts_only") is True
    assert OUT_LAST.exists()


def test_trading_policy_chain_evidence_happy_path_records_consistency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    # Prepare minimal upstream SSOT inputs.
    _write_json(
        tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json",
        {"window_end": "2026-02-09"},
    )
    _write_json(
        tmp_path / "runtime_data" / "trading_policy_tuning_last.json",
        {"window_end": "2026-02-09", "best": {"candidate": {"target_cash_ratio": 0.2}, "score": 1.23}},
    )
    _write_json(
        tmp_path / "runtime_data" / "paper_active" / "paper_auto_evolution_last.json",
        {
            "window_end": "2026-02-09",
            "decision": {"apply": False, "reason": "awaiting_manual_ack"},
            "manual_review": {"required": True, "item_id": "paper_auto_evolution:2026-02-09", "acked": False},
        },
    )
    _write_json(
        tmp_path / "runtime_data" / "paper_active" / "trading_policy_config.json",
        {"window_end": "2026-02-09", "target_cash_ratio": 0.2},
    )

    from zservices.trading.trading_policy_chain_evidence_service import (
        OUT_LAST,
        generate_trading_policy_chain_evidence_report,
    )

    rep = generate_trading_policy_chain_evidence_report(
        offline_eval_path=tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json",
        write=True,
    )
    assert OUT_LAST.exists()

    consistency_raw = rep.get("consistency")
    cons: dict[str, Any] = consistency_raw if isinstance(consistency_raw, dict) else {}
    assert cons.get("offline_eval_vs_tuning_window_end_equal") is True
