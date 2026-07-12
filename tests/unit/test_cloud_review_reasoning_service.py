"""
文件路径：tests/unit/test_cloud_review_reasoning_service.py
文件名：test_cloud_review_reasoning_service.py
文件职责：保护云端只读复盘结果的最小契约，避免外部系统返回不完整结果直接混入项目。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.review.cloud_review_reasoning_service import materialize_cloud_review_reasoning


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(row) for row in value]


def _require_texts(value: object) -> list[str]:
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    return [item for item in value if isinstance(item, str)]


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
    assert _require_texts(_require_object(result["validation"])["issues"]) == []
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
    issues = _require_texts(_require_object(result["validation"])["issues"])
    assert "attribution_breakdown_sum_not_1:0.900000" in issues
    assert "guard_grade_invalid:Z" in issues
    assert "read_only_must_be_true" in issues


def test_materialize_cloud_review_reasoning_accepts_realistic_synonym_fields(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data" / "test"
    payload_json = output_root / "review" / "cloud_review_payload_last.json"
    response_json = tmp_path / "tmp" / "cloud_review_response.json"
    _write_json(payload_json, {"as_of_date": "2026-03-28", "read_only": True})
    _write_json(
        response_json,
        {
            "primary_cause": {
                "summary": "最主要问题是没有形成有效订单",
                "evidence_refs": ["review_case_pack"],
            },
            "attribution_breakdown": [
                {"factor": "有效信号不足", "weight": 0.6, "detail": "主因"},
                {"title": "治理证据不足", "weight": 0.4, "summary": "次因"},
            ],
            "guard_grade": "A",
            "read_only": True,
            "recommendations": {
                "D_next_step_minimal_actionable_optimization": [
                    {"recommended": "先补 paper 验证"},
                    {"alternative": "再做回放核对"},
                ]
            },
            "missing_facts": [{"point": "缺少更多 real case"}],
        },
    )

    result = materialize_cloud_review_reasoning(
        response_json_path=response_json,
        payload_json_path=payload_json,
        output_root=output_root,
        write=True,
    )

    assert result["status"] == "ok"
    assert _require_object(result["primary_cause"])["code"] == "primary_cause"
    attribution_breakdown = _require_object_rows(result["attribution_breakdown"])
    assert attribution_breakdown[0]["code"] == "factor_1"
    assert attribution_breakdown[1]["code"] == "factor_2"
    assert result["recommendations"] == ["先补 paper 验证", "再做回放核对"]
    assert result["missing_facts"] == ["缺少更多 real case"]


def test_materialize_cloud_review_reasoning_persists_scene_fields_and_scene_last_pointer(tmp_path: Path) -> None:
    output_root = tmp_path / "runtime_data" / "test"
    payload_json = output_root / "review" / "cloud_review_payload_last.json"
    response_json = tmp_path / "tmp" / "cloud_review_response.json"
    _write_json(
        payload_json,
        {
            "as_of_date": "2026-03-28",
            "read_only": True,
            "review_scene": "paper_trading_window",
            "scene_label": "纸面交易窗口复盘",
            "evidence_level": "paper",
            "window_type": "rolling_window",
            "window_start": "2026-03-01",
            "window_end": "2026-03-28",
            "producer_task_type": "paper_trading_window",
            "scene_context": {"paper_status": "ok"},
            "model_context": {"latest_training_by_trader": []},
        },
    )
    _write_json(
        response_json,
        {
            "primary_cause": {"code": "paper_edge_unproven", "summary": "纸面窗口优势还没稳定", "evidence_refs": ["review_case_pack"]},
            "attribution_breakdown": [{"code": "paper_edge_unproven", "weight": 1.0, "summary": "主因"}],
            "guard_grade": "B",
            "read_only": True,
            "recommendations": ["继续观察一段纸面窗口"],
            "missing_facts": [],
        },
    )

    result = materialize_cloud_review_reasoning(
        response_json_path=response_json,
        payload_json_path=payload_json,
        output_root=output_root,
        write=True,
    )

    scene_last_path = output_root / "review" / "cloud_review_scene_last" / "paper_trading_window.json"
    scene_hist_dir = output_root / "review" / "cloud_review_scene_history" / "paper_trading_window"
    assert result["status"] == "ok"
    assert result["review_scene"] == "paper_trading_window"
    assert result["scene_label"] == "纸面交易窗口复盘"
    assert result["evidence_level"] == "paper"
    assert result["window_end"] == "2026-03-28"
    assert _require_object(result["scene_context"])["paper_status"] == "ok"
    assert scene_last_path.exists()
    assert len(list(scene_hist_dir.glob("*.json"))) == 1
    scene_last = _require_object(json.loads(scene_last_path.read_text(encoding="utf-8")))
    assert scene_last["review_scene"] == "paper_trading_window"
