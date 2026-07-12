"""
文件路径：tests/unit/test_ssot_schema_smoke.py
文件名：test_ssot_schema_smoke.py
文件职责：轻量 schema smoke tests（不引入 TypedDict/Protocol），用于防止 SSOT 字段口径漂移导致"赚钱证据链"误导。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest


def _validate_offline_eval_minimal(obj: dict[str, object]) -> list[str]:
    errs: list[str] = []
    if not isinstance(obj.get("run_id"), str) or not str(obj.get("run_id")).strip():
        errs.append("run_id")
    if not isinstance(obj.get("generated_at"), str) or not str(obj.get("generated_at")).strip():
        errs.append("generated_at")
    if not isinstance(obj.get("window_end"), str) or not str(obj.get("window_end")).strip():
        errs.append("window_end")
    results = obj.get("results")
    if not isinstance(results, dict) or not results:
        errs.append("results")
    return errs


def _validate_promotion_evidence_minimal(obj: dict[str, object]) -> list[str]:
    errs: list[str] = []
    if not isinstance(obj.get("run_id"), str) or not str(obj.get("run_id")).strip():
        errs.append("run_id")
    if not isinstance(obj.get("generated_at"), str) or not str(obj.get("generated_at")).strip():
        errs.append("generated_at")
    rec = obj.get("recommendation")
    if not isinstance(rec, dict) or not rec:
        errs.append("recommendation")
        return errs
    for k in ("status", "decision", "reason"):
        if not isinstance(rec.get(k), str) or not str(rec.get(k)).strip():
            errs.append(f"recommendation.{k}")
    return errs


def test_offline_eval_ssot_minimal_schema_smoke() -> None:
    obj: dict[str, object] = {
        "run_id": "offline_eval_demo",
        "generated_at": "2026-02-04T00:00:00Z",
        "window_end": "2026-02-03",
        "results": {"stable__60": {"candidate": {"metrics": {"success": True}}}},
    }
    assert _validate_offline_eval_minimal(obj) == []


def test_promotion_evidence_ssot_minimal_schema_smoke() -> None:
    obj: dict[str, object] = {
        "run_id": "promotion_evidence_demo",
        "generated_at": "2026-02-04T00:00:00Z",
        "recommendation": {
            "status": "pending_review",
            "decision": "propose_keep_default",
            "reason": "ok",
        },
    }
    assert _validate_promotion_evidence_minimal(obj) == []


def test_manual_review_item_id_contract_smoke() -> None:
    from zservices.governance.manual_review_item_ids import (
        promotion_evidence_item_id,
        rl_step_c_bounded_transfer_item_id,
        stock_selector_auto_promotion_item_id,
        stock_selector_quality_repair_item_id,
    )

    payload: dict[str, object] = {"run_id": "abc", "generated_at": "2026-02-04T00:00:00Z"}
    assert promotion_evidence_item_id(payload) == "promotion_evidence:abc"

    payload2: dict[str, object] = {"generated_at": "2026-02-04T00:00:00Z"}
    assert promotion_evidence_item_id(payload2) == "promotion_evidence:2026-02-04T00:00:00Z"

    payload3: dict[str, object] = {
        "generated_at": "2026-03-27T12:00:00Z",
        "decision": {"version_id_after": "lgbm_ranker__2026-03-27__job_new"},
    }
    assert stock_selector_auto_promotion_item_id(payload3) == "stock_selector_auto_promotion:lgbm_ranker__2026-03-27__job_new"
    assert stock_selector_quality_repair_item_id(payload) == "stock_selector_quality_repair:abc"
    payload4: dict[str, object] = {"field": "effective_scores", "generated_at": "2026-04-26T09:00:00+00:00"}
    assert (
        rl_step_c_bounded_transfer_item_id(payload4)
        == "rl_step_c_bounded_transfer:effective_scores:2026-04-26T09:00:00+00:00"
    )


def test_manual_review_optional_snapshots_includes_d1d2_when_present(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zui.services.manual_review_data_service import list_optional_review_snapshots

    monkeypatch.chdir(tmp_path)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    d1d2: dict[str, object] = {
        "run_id": "demo",
        "generated_at": "2026-02-04T00:00:00Z",
        "facts_only": True,
        "as_of_date": "2026-02-03",
        "checks": {
            "status": "success",
            "plan_exists": True,
            "snapshot_exists": True,
            "plan_diag_has_universe_exclusions": True,
            "plan_diag_exec_has_summary": True,
            "plan_metadata_has_cost_model": True,
            "plan_cost_model_has_transaction_cost_rate": True,
            "offline_eval_exists": True,
        },
    }
    (tmp_path / "runtime_data" / "d1d2_evidence_chain_last.json").write_text(
        json.dumps(d1d2, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    items = list_optional_review_snapshots()
    assert any("D1/D2 证据链完整性" in getattr(it, "title", "") for it in items)


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"run_id": "x"},
        {"run_id": "x", "generated_at": "t", "window_end": "d"},
    ],
)
def test_offline_eval_schema_smoke_rejects_missing_fields(bad: dict[str, object]) -> None:
    assert _validate_offline_eval_minimal(bad) != []
