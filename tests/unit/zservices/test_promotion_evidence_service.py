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

    out = generate_promotion_evidence_report(
        offline_eval_last_path=offline_eval_last,
        preferred_horizon=60,
        min_traders_with_governed=2,
        write=True,
    )

    assert Path(OUT_LAST).exists()
    rec = out.get("recommendation") if isinstance(out.get("recommendation"), dict) else {}
    assert rec.get("status") == "pending_review"
    assert rec.get("decision") == "propose_enforce_governed"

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
