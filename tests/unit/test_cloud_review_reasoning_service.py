"""
文件路径：tests/unit/test_cloud_review_reasoning_service.py
文件名：test_cloud_review_reasoning_service.py
文件职责：保护云端只读复盘结果的最小契约，避免外部系统返回不完整结果直接混入项目。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.review.cloud_review_reasoning_service import materialize_cloud_review_reasoning


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_materialize_cloud_review_reasoning_writes_valid_result(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data" / "test"
    payload_json = output_root / "review" / "cloud_review_payload_last.json"
    response_json = tmp_path / "tmp" / "cloud_review_response.json"
    _write_json(
        payload_json,
        {
            "as_of_date": "2026-03-28",
            "read_only": True,
            "artifacts": {"review_case_pack": {"case_meta": {"as_of_date": "2026-03-28"}}},
        },
    )
    _write_json(
        response_json,
        {
            "primary_cause": {"code": "edge_not_proven", "summary": "当前优势还没被正式证据证明", "evidence_refs": ["review_case_pack"]},
            "attribution_breakdown": [
                {"code": "edge_not_proven", "weight": 0.7, "summary": "主因"},
                {"code": "execution_gap", "weight": 0.3, "summary": "次因"},
            ],
            "guard_grade": "B",
            "read_only": True,
            "recommendations": ["先补 paper 验证"],
            "missing_facts": [],
        },
    )

    result = materialize_cloud_review_reasoning(
        response_json_path=response_json,
        payload_json_path=payload_json,
        output_root=output_root,
        write=True,
    )

    assert result["status"] == "ok"
    assert result["read_only"] is True
    assert result["guard_grade"] == "B"
    assert result["validation"]["issues"] == []
    assert (output_root / "review" / "cloud_review_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "cloud_review_last.json").exists()


def test_materialize_cloud_review_reasoning_fail_closed_on_invalid_breakdown(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data" / "test"
    payload_json = output_root / "review" / "cloud_review_payload_last.json"
    response_json = tmp_path / "tmp" / "cloud_review_response.json"
    _write_json(payload_json, {"as_of_date": "2026-03-28", "read_only": True})
    _write_json(
        response_json,
        {
            "primary_cause": {"code": "x", "summary": "y"},
            "attribution_breakdown": [{"code": "x", "weight": 0.9}],
            "guard_grade": "Z",
            "read_only": False,
        },
    )

    result = materialize_cloud_review_reasoning(
        response_json_path=response_json,
        payload_json_path=payload_json,
        output_root=output_root,
        write=True,
    )

    assert result["status"] == "invalid_cloud_review_response"
    assert "attribution_breakdown_sum_not_1:0.900000" in result["validation"]["issues"]
    assert "guard_grade_invalid:Z" in result["validation"]["issues"]
    assert "read_only_must_be_true" in result["validation"]["issues"]
