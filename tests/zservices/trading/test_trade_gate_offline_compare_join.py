from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from zservices.trading import trade_gate_offline_compare_service as svc


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_join_days_exact_match(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    monkeypatch.setattr(svc, "A_POST_SIGNAL_HISTORY_DIR", a_dir)
    monkeypatch.setattr(svc, "B_PRE_EXEC_HISTORY_DIR", b_dir)

    _write_json(
        a_dir / "2025-01-02_wf1_trade_gate_post_signal.json",
        {
            "signals_summary": {
                "artifacts": {"signals_csv_history": "runtime_data/daily_signals/signals_history/2025-01-02_wf1_signals.csv"},
                "governance": {"cap_factor": 0.8},
            }
        },
    )
    _write_json(
        b_dir / "2025-01-02_wf1_trade_gate_pre_execution.json",
        {
            "trade_gate_pre_execution": {
                "evidence": {"recommendation": {"recommended_trade_enabled": False, "recommended_decision": "BLOCK"}}
            }
        },
    )

    days, stats = svc._join_days_internal(window_days=0, allow_date_fallback=True)
    assert len(days) == 1
    assert days[0].as_of_date == "2025-01-02"
    assert days[0].workflow_id == "wf1"
    assert days[0].join_mode == "exact"
    assert days[0].post_workflow_id is None
    assert days[0].block_recommended is True
    assert stats["exact_joined_days"] == 1
    assert stats["date_fallback_joined_days"] == 0


def test_join_days_date_only_fallback_when_unique(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    monkeypatch.setattr(svc, "A_POST_SIGNAL_HISTORY_DIR", a_dir)
    monkeypatch.setattr(svc, "B_PRE_EXEC_HISTORY_DIR", b_dir)

    _write_json(
        a_dir / "2025-01-02_wf_post_trade_gate_post_signal.json",
        {
            "signals_summary": {
                "artifacts": {"signals_csv_history": "x.csv"},
                "governance": {"cap_factor": 0.7},
            }
        },
    )
    _write_json(
        b_dir / "2025-01-02_wf_pre_trade_gate_pre_execution.json",
        {
            "trade_gate_pre_execution": {
                "evidence": {"recommendation": {"recommended_trade_enabled": True, "recommended_decision": "PASS"}}
            }
        },
    )

    days, stats = svc._join_days_internal(window_days=0, allow_date_fallback=True)
    assert len(days) == 1
    assert days[0].as_of_date == "2025-01-02"
    assert days[0].workflow_id == "wf_pre"  # B is final SSOT
    assert days[0].post_workflow_id == "wf_post"
    assert days[0].join_mode == "date_only_unique"
    assert stats["exact_joined_days"] == 0
    assert stats["date_fallback_joined_days"] == 1


def test_join_days_no_fallback_when_ambiguous(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    a_dir = tmp_path / "a"
    b_dir = tmp_path / "b"
    monkeypatch.setattr(svc, "A_POST_SIGNAL_HISTORY_DIR", a_dir)
    monkeypatch.setattr(svc, "B_PRE_EXEC_HISTORY_DIR", b_dir)

    _write_json(
        a_dir / "2025-01-02_wf_post_1_trade_gate_post_signal.json",
        {"signals_summary": {"artifacts": {"signals_csv_history": "x1.csv"}}},
    )
    _write_json(
        a_dir / "2025-01-02_wf_post_2_trade_gate_post_signal.json",
        {"signals_summary": {"artifacts": {"signals_csv_history": "x2.csv"}}},
    )
    _write_json(
        b_dir / "2025-01-02_wf_pre_trade_gate_pre_execution.json",
        {"trade_gate_pre_execution": {"evidence": {"recommendation": {}}}},
    )

    days, stats = svc._join_days_internal(window_days=0, allow_date_fallback=True)
    assert days == []
    assert stats["date_fallback_joined_days"] == 0
    assert stats["ambiguous_unjoined_dates"] >= 1
