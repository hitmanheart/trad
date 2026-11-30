"""
文件路径：tests/unit/test_manual_review_ack_copy.py
文件名：test_manual_review_ack_copy.py
文件职责：保护人工审核相关页面的 ack 展示口径，避免 UI 把"已阅/已知悉"误讲成"已放行/已生效"。
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import pytest

from zui.services.manual_review_data_service import (
    format_ack_status_caption,
    list_pending_manual_reviews,
    load_ai_trading_retro_review,
)


def test_format_ack_status_caption_unacked_is_still_pending_human_review() -> None:
    assert format_ack_status_caption(acked=False, ack_at=None) == "未确认（仍需人工查看/知悉）"


def test_format_ack_status_caption_acked_is_only_acknowledged_not_effective() -> None:
    out = format_ack_status_caption(acked=True, ack_at="2026-03-09T00:00:00Z")
    assert "仅表示已阅/已知悉" in out
    assert "ack_at=2026-03-09T00:00:00Z" in out


def _retro_fixture(
    root: Path, *, key: str, has_proposals: bool, evidence_status: str = "ready",
) -> Path:
    period = {"kind": "weekly", "key": key}
    evidence = {"period": period, "forward_evaluation": {"status": evidence_status, "outcome_dates": ["2026-09-30"]}}
    digest = hashlib.sha256(
        json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    evidence["evidence_sha256"] = digest
    review = {
        "period_kind": "weekly", "period_key": key, "evidence_sha256": digest,
        "status": "ready" if has_proposals else "insufficient_evidence",
        "summary": "proposal summary", "findings": [], "proposals": [{
            "proposal_id": "candidate-test", "target": "trading-decision", "proposal_status": "trial",
            "observed_trigger": "trigger evidence", "counterexamples": ["contrary case"],
            "invalidation": "invalid condition", "rollback": "previous version", "trade_off": "exposure cost",
            "smallest_change": "narrow method", "acceptance_test": "forward check",
            "evidence_refs": ["/forward_evaluation/outcome_dates/0"],
        }] if has_proposals else [],
    }
    manifest = {"period": period, "status": "ready", "ai_review_status": "validated", "evidence_sha256": digest}
    root.mkdir(parents=True)
    for name, payload in (("evidence.json", evidence), ("review.validated.json", review), ("manifest.json", manifest)):
        (root / name).write_text(json.dumps(payload), encoding="utf-8")
    return root / "review.validated.json"


def test_retro_older_candidate_survives_three_newer_empty_reports_and_reads_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    root = tmp_path / "ai_trading/runtime/retro/weekly"
    old = _retro_fixture(root / "2026-W36", key="2026-W36", has_proposals=True)
    os.utime(old, (1, 1))
    for key in ("2026-W37", "2026-W38", "2026-W39"):
        _retro_fixture(root / key, key=key, has_proposals=False)
    before = {p: p.read_bytes() for p in root.rglob("*.json")}
    items = [item for item in list_pending_manual_reviews() if item.item_id.startswith("ai_trading_retro:")]
    assert len(items) == 1
    loaded = load_ai_trading_retro_review(items[0])
    assert loaded is not None
    review, evidence = loaded
    assert review["summary"] == "proposal summary"
    assert evidence["forward_evaluation"] == {"status": "ready", "outcome_dates": ["2026-09-30"]}
    assert before == {p: p.read_bytes() for p in root.rglob("*.json")}


@pytest.mark.parametrize("problem", ["digest", "period", "missing", "outside"])
def test_retro_detail_rejects_unavailable_or_mismatched_sources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str,
) -> None:
    from dataclasses import replace

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "ai_trading/runtime/retro/weekly/2026-W36"
    path = _retro_fixture(root, key="2026-W36", has_proposals=True)
    item = next(item for item in list_pending_manual_reviews() if item.item_id.startswith("ai_trading_retro:"))
    if problem == "missing":
        (root / "evidence.json").unlink()
    elif problem == "outside":
        item = replace(item, detail_hint=str(tmp_path / "outside/review.validated.json"))
    else:
        payload = json.loads(path.read_text())
        payload["evidence_sha256" if problem == "digest" else "period_key"] = "incorrect"
        path.write_text(json.dumps(payload), encoding="utf-8")
    assert load_ai_trading_retro_review(item) is None


@pytest.mark.parametrize("problem", ["evidence_unavailable", "review_insufficient", "evidence_digest"])
def test_retro_pending_list_and_detail_require_matching_mature_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, problem: str,
) -> None:
    from dataclasses import replace

    monkeypatch.chdir(tmp_path)
    root = tmp_path / "ai_trading/runtime/retro/weekly"
    _retro_fixture(root / "2026-W36", key="2026-W36", has_proposals=True)
    valid_item, = [item for item in list_pending_manual_reviews() if item.item_id.startswith("ai_trading_retro:")]
    path = _retro_fixture(
        root / "2026-W48", key="2026-W48", has_proposals=True,
        evidence_status="unavailable" if problem == "evidence_unavailable" else "ready",
    )
    if problem != "evidence_unavailable":
        review = json.loads(path.read_bytes())
        if problem == "review_insufficient":
            review["status"] = "insufficient_evidence"
        else:
            review["evidence_sha256"] = "0" * 64
        path.write_text(json.dumps(review), encoding="utf-8")

    items = [item.item_id for item in list_pending_manual_reviews() if item.item_id.startswith("ai_trading_retro:")]
    forced_item = replace(valid_item, item_id="ai_trading_retro:2026-W48", detail_hint=str(path))
    assert items == ["ai_trading_retro:2026-W36"]
    assert load_ai_trading_retro_review(forced_item) is None
