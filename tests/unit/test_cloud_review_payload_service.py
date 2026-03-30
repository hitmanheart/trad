"""
文件路径：tests/unit/test_cloud_review_payload_service.py
文件名：test_cloud_review_payload_service.py
文件职责：保护云端 AI 只读输入打包器的最小契约，避免后续重新拼第二套输入链。
"""

from __future__ import annotations

import json
from pathlib import Path

from zservices.preflight.cloud_review_payload_service import generate_cloud_review_payload


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_generate_cloud_review_payload_reads_required_artifacts_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}, "local_hypothesis_candidates": []},
    )
    _write_json(
        input_root / "review" / "review_memory_last.json",
        {
            "as_of_date": "2026-03-28",
            "active_experience_warnings": [{"code": "x"}],
            "pattern_memory": [
                {
                    "code": "x",
                    "first_hit_date": "2026-03-20",
                    "real_hit_count": 1,
                    "paper_hit_count": 1,
                    "research_hit_count": 0,
                    "evidence_strength": "real_supported",
                    "promotion_status": "promoted_warning",
                }
            ],
        },
    )
    _write_json(
        input_root / "review" / "strategy_quality_last.json",
        {"as_of_date": "2026-03-28", "top_issue_codes": [{"code": "y"}]},
    )
    _write_json(input_root / "trading_plan_brief_last.json", {"as_of_date": "2026-03-28", "status": "ok"})
    _write_json(
        input_root / "market_env_regime_similarity_last.json",
        {"as_of_date": "2026-03-28", "status": "ok"},
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    assert payload["status"] == "ok"
    assert payload["read_only"] is True
    assert payload["as_of_date"] == "2026-03-28"
    assert payload["review_request"]["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert payload["prompt_contract"]["name"] == "cloud_review_reasoning_v1"
    assert "payload=" in payload["prompt_bundle"]["user_prompt"]
    assert set(payload["artifacts"].keys()) == {
        "review_case_pack",
        "review_memory",
        "strategy_quality",
        "trading_plan_brief",
        "market_env_regime_similarity",
    }
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["promotion_status"] == "promoted_warning"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["evidence_strength"] == "real_supported"
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_fail_closed_on_missing_required_inputs(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"
    _write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}},
    )
    _write_json(
        prompt_path,
        {
            "schema_version": "cloud_review_prompt_v1",
            "name": "cloud_review_reasoning_v1",
            "system_prompt": "system",
            "user_prompt_template": "payload={payload_json}",
        },
    )

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    assert payload["status"] == "missing_required_inputs"
    assert payload["missing_required_inputs"] == ["review_memory", "strategy_quality"]
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()
