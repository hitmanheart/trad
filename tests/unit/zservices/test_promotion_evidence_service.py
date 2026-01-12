"""
文件路径：tests/unit/zservices/test_promotion_evidence_service.py
文件名：test_promotion_evidence_service.py
主要功能/职责：回归保护：PromotionEvidence 证据生成应基于本地 SSOT，可回放且不依赖 Web/DI。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _mk_offline_eval_report(*, window_end: str, cand: float, eq: float, gov: float) -> dict:
    # Minimal shape required by PromotionEvidence (results + window_end).
    def _row() -> dict:
        return {
            "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": eq}}},
            "candidate": {"metrics": {"success": True, "total_return": cand}},
            "candidate_governed": {"metrics": {"success": True, "total_return": gov}},
        }

    out: dict = {
        "run_id": f"offline_eval_{window_end}",
        "generated_at": "2026-01-11T00:00:00+00:00",
        "window_end": window_end,
        "results": {},
    }
    for h in (20, 60):
        out["results"][f"stable__{h}"] = _row()
        out["results"][f"trend__{h}"] = _row()
    return out


def test_generate_promotion_evidence_smoke(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import (
        OUT_LAST,
        generate_promotion_evidence_report,
    )
    from zui.services.manual_review_data_service import list_pending_manual_reviews

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(
        offline_eval_last,
        {
            "run_id": "abc",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "window_end": "2026-01-10",
            "results": {
                "stable__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.10}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.12}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.15}},
                },
                "trend__60": {
                    "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.05}}},
                    "candidate": {"metrics": {"success": True, "total_return": 0.06}},
                    "candidate_governed": {"metrics": {"success": True, "total_return": 0.09}},
                },
            },
        },
    )

    # Provide offline-eval history to satisfy profitability gate (D0-2).
    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    for d in ["2026-01-06", "2026-01-05", "2026-01-04", "2026-01-03"]:
        _write_json(hist_dir / f"{d}_offline_eval.json", _mk_offline_eval_report(window_end=d, cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        preferred_horizon=60,
        min_traders_with_governed=2,
        write=True,
    )

    assert Path(OUT_LAST).exists()
    assert out["profitability_gate"]["status"] == "pass"
    rec = out.get("recommendation") if isinstance(out.get("recommendation"), dict) else {}
    assert rec.get("status") == "pending_review"
    assert rec.get("decision") == "propose_enforce_governed"
    assert rec.get("profitability_gate_status") == "pass"

    # ManualReview should surface this as a pending item (no auto switch).
    pending = list_pending_manual_reviews()
    assert any(getattr(it, "page_key", "") == "promotion_review" for it in pending)


@pytest.mark.parametrize("decision", ["propose_keep_default", "propose_enforce_governed"])
def test_manual_review_ack_roundtrip(tmp_path: Path, monkeypatch, decision: str) -> None:
    from zui.services.manual_review_data_service import acknowledge, is_acknowledged

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    _write_json(
        tmp_path / "runtime_data" / "promotion_evidence_last.json",
        {
            "run_id": "promotion_evidence_demo",
            "generated_at": "2026-01-11T00:00:00+00:00",
            "recommendation": {"status": "pending_review", "decision": decision, "reason": "x"},
        },
    )

    item_id = "promotion_evidence:promotion_evidence_demo"
    assert is_acknowledged(item_id=item_id) is False
    assert acknowledge(item_id=item_id, note="ok") is True
    assert is_acknowledged(item_id=item_id) is True


def test_profitability_gate_failure_overrides_recommendation(tmp_path: Path, monkeypatch) -> None:
    from zservices.trading.promotion_evidence_service import generate_promotion_evidence_report

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    offline_eval_last = tmp_path / "runtime_data" / "trading_plan_offline_eval_last.json"
    _write_json(offline_eval_last, _mk_offline_eval_report(window_end="2026-01-10", cand=0.12, eq=0.10, gov=0.15))

    hist_dir = tmp_path / "runtime_data" / "trading_plan_offline_eval_history"
    _write_json(hist_dir / "2026-01-06_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-06", cand=0.12, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-05_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-05", cand=0.12, eq=0.10, gov=0.15))
    # One failing week: candidate underperforms equal_weight.
    _write_json(hist_dir / "2026-01-04_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-04", cand=0.08, eq=0.10, gov=0.15))
    _write_json(hist_dir / "2026-01-03_offline_eval.json", _mk_offline_eval_report(window_end="2026-01-03", cand=0.12, eq=0.10, gov=0.15))

    out = generate_promotion_evidence_report(offline_eval_last_path=offline_eval_last, write=False)
    assert out["profitability_gate"]["status"] == "fail"
    rec = out["recommendation"]
    assert rec["decision"] == "propose_pause_and_investigate"
    assert rec["reason"] == "profitability_gate_failed"
