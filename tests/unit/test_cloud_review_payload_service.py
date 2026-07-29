"""
文件路径：tests/unit/test_cloud_review_payload_service.py
文件名：test_cloud_review_payload_service.py
文件职责：保护云端 AI 只读输入打包器的最小契约，避免后续重新拼第二套输入链。
"""

from __future__ import annotations

import json
from collections.abc import Iterator, KeysView
from pathlib import Path
from typing import get_type_hints

import pytest

from tests.unit.cloud_review_payload_test_fixtures import (
    seed_default_cloud_review_inputs,
    seed_training_post_eval_cloud_review_inputs,
    write_cloud_review_prompt,
    write_json,
)
from zservices.preflight.cloud_review_payload_service import (
    _build_analysis_request_with_evidence,
    _build_scene_metadata,
    describe_cloud_review_scene,
    generate_cloud_review_payload,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)


class _CheckedJson:
    """测试侧动态 JSON 的运行时类型边界。"""

    def __init__(self, value: object) -> None:
        self.value = value

    def __getitem__(self, key: str | int | slice) -> _CheckedJson:
        if isinstance(key, str):
            assert isinstance(self.value, dict)
            assert key in self.value
            return _CheckedJson(self.value[key])
        assert isinstance(self.value, list)
        return _CheckedJson(self.value[key])

    def __contains__(self, item: object) -> bool:
        assert isinstance(self.value, (dict, list, str))
        if isinstance(self.value, str):
            assert isinstance(item, str)
        return item in self.value

    def __eq__(self, other: object) -> bool:
        return self.value == (other.value if isinstance(other, _CheckedJson) else other)

    def __bool__(self) -> bool:
        return bool(self.value)

    def __str__(self) -> str:
        return str(self.value)

    def __repr__(self) -> str:
        return repr(self.value)

    def keys(self) -> KeysView[str]:
        assert isinstance(self.value, dict)
        assert all(isinstance(key, str) for key in self.value)
        return self.value.keys()

    def __iter__(self) -> Iterator[_CheckedJson]:
        assert isinstance(self.value, list)
        return iter(_CheckedJson(item) for item in self.value)

    def endswith(self, suffix: str) -> bool:
        assert isinstance(self.value, str)
        return self.value.endswith(suffix)

    def is_bool(self, expected: bool) -> bool:
        assert isinstance(self.value, bool)
        return self.value is expected


def test_cloud_review_request_and_scene_metadata_contracts_are_typed() -> None:
    request_hints = get_type_hints(_build_analysis_request_with_evidence)
    metadata_hints = get_type_hints(_build_scene_metadata)

    review_request = _build_analysis_request_with_evidence(
        as_of_date="2026-03-28",
        review_scene="training_post_eval",
        formal_evidence_summary={"offline_eval": {"status": "ok"}},
    )
    scene_metadata = _build_scene_metadata(
        review_scene="training_post_eval",
        producer_task_type="rl_high_budget_training",
        as_of_date="2026-03-28",
        review_case_pack={"case_meta": {"source_lane": "real", "case_id": "case-1"}},
        scene_artifacts={
            "rl_training_batch_last": {
                "status": "ok",
                "started_at_utc": "2026-03-27T01:00:00+00:00",
                "finished_at_utc": "2026-03-28T02:00:00+00:00",
            },
            "training_history_latest": {
                "latest_by_trader": [{"trader_type": "stable"}],
            },
            "_paths": {"rl_training_batch_last": "runtime_data/tmp/rl_training_batch_last.json"},
        },
    )

    assert request_hints["return"].__name__ == "CloudReviewAnalysisRequest"
    assert metadata_hints["return"].__name__ == "CloudReviewSceneMetadata"
    assert review_request["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert "只读分析，不得自动改正式交易计划、晋级结果或训练参数。" in review_request["guardrails"]
    assert scene_metadata["review_scene"] == "training_post_eval"
    assert scene_metadata["evidence_level"] == "offline_eval"
    assert scene_metadata["window_type"] == "post_training_eval"
    assert _CheckedJson(scene_metadata)["scene_context"]["training_review_target"]["source_boundary"] == "formal_training_batch_latest"
    assert _CheckedJson(scene_metadata)["model_context"]["latest_training_by_trader"] == [{"trader_type": "stable"}]


def test_generate_cloud_review_payload_reads_required_artifacts_and_writes_test_root(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_default_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["read_only"].is_bool(True)
    assert payload["as_of_date"] == "2026-03-28"
    assert payload["review_request"]["evidence_priority"] == ["real", "paper", "backfill", "replay"]
    assert payload["review_request"]["rootcause_order"] == ["formal_evaluation", "cognitive_review"]
    assert payload["prompt_contract"]["name"] == "cloud_review_reasoning_v1"
    assert "payload=" in payload["prompt_bundle"]["user_prompt"]
    assert set(payload["artifacts"].keys()) == {
        "review_case_pack",
        "review_memory",
        "strategy_quality",
        "stock_selection_quality",
        "style_fit_shadow_report",
        "held_action_score_report",
        "stock_selection_quality_weekly_rollup",
        "stock_selection_quality_regime_slice",
        "stock_selection_factor_governance",
        "trading_plan_brief",
        "market_env_regime_similarity",
    }
    assert payload["artifacts"]["stock_selection_quality"]["source"] == "candidate_history_live_scores"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["promotion_status"] == "promoted_warning"
    assert payload["artifacts"]["review_memory"]["pattern_memory"][0]["evidence_strength"] == "real_supported"
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()
    assert not (tmp_path / "runtime_data" / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_fail_closed_on_missing_required_inputs(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"
    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"}},
    )
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            write=True,
        )
    )

    assert payload["status"] == "missing_required_inputs"
    assert payload["missing_required_inputs"] == ["review_memory", "strategy_quality"]
    assert (output_root / "review" / "cloud_review_payload_last.json").exists()


def test_generate_cloud_review_payload_bounds_provider_prompt_but_preserves_local_artifacts(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_default_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)
    huge_case = {
        "case_meta": {"as_of_date": "2026-03-28", "source_lane": "real"},
        "large_repeated_detail": "x" * 300_000,
    }
    write_json(input_root / "review" / "review_case_pack_last.json", huge_case)

    payload = generate_cloud_review_payload(
        input_root=input_root,
        output_root=output_root,
        prompt_path=prompt_path,
        write=True,
    )

    prompt_bundle = payload.get("prompt_bundle")
    artifacts = payload.get("artifacts")
    assert isinstance(prompt_bundle, dict)
    assert isinstance(artifacts, dict)
    assert prompt_bundle["cloud_prompt_compacted"] is True
    assert isinstance(prompt_bundle["cloud_prompt_payload_chars"], int)
    assert isinstance(prompt_bundle["cloud_prompt_payload_char_limit"], int)
    assert prompt_bundle["cloud_prompt_payload_chars"] <= prompt_bundle["cloud_prompt_payload_char_limit"]
    assert len(str(artifacts["review_case_pack"]["large_repeated_detail"])) == 300_000
    assert "cloud_prompt_truncated" in str(prompt_bundle["user_prompt"])
    persisted = json.loads((output_root / "review" / "cloud_review_payload_last.json").read_text(encoding="utf-8"))
    assert persisted["artifacts"]["review_case_pack"]["large_repeated_detail"] == "x" * 300_000




def test_generate_cloud_review_payload_supports_paper_trading_window_scene(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    write_json(
        input_root / "review" / "review_case_pack_last.json",
        {"case_meta": {"as_of_date": "2026-03-28", "source_lane": "paper", "case_id": "case-paper"}},
    )
    write_json(input_root / "review" / "review_memory_last.json", {"as_of_date": "2026-03-28"})
    write_json(input_root / "review" / "strategy_quality_last.json", {"as_of_date": "2026-03-28"})
    write_json(
        input_root / "paper_trading_last.json",
        {
            "status": "ok",
            "window_start": "2026-03-01",
            "window_end": "2026-03-28",
        },
    )
    write_json(
        input_root / "paper_active" / "paper_auto_evolution_last.json",
        {"status": "ok"},
    )
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            producer_task_type="paper_trading_window",
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "paper_trading_window"
    assert payload["evidence_level"] == "paper"
    assert payload["window_type"] == "rolling_window"
    assert payload["window_start"] == "2026-03-01"
    assert payload["window_end"] == "2026-03-28"
    assert payload["scene_context"]["paper_status"] == "ok"
    assert payload["scene_context"]["paper_auto_evolution_status"] == "ok"
    assert payload["scene_artifacts"]["paper_trading_last"]["status"] == "ok"


def test_generate_cloud_review_payload_accepts_manual_compat_producer_as_training_post_eval(tmp_path: Path) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_training_post_eval_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            producer_task_type="rl_manual_compat_training",
            write=True,
        )
    )

    assert payload["status"] == "ok"
    assert payload["review_scene"] == "training_post_eval"
    assert payload["producer_task_type"] == "rl_manual_compat_training"


def test_cloud_review_scene_catalog_helpers_are_human_readable() -> None:
    catalog = get_cloud_review_scene_catalog()
    by_scene = {str(item.get("scene") or ""): item for item in catalog}

    assert len(catalog) == 5
    assert humanize_cloud_review_scene("training_post_eval") == "训练后复盘"
    assert "RL 训练" in describe_cloud_review_scene("training_post_eval")
    assert resolve_cloud_review_producer_task_type("governance_case") == "review_case_pack"
    assert resolve_cloud_review_producer_task_type("paper_trading_window") == "paper_trading_window"
    assert str((by_scene.get("training_post_eval") or {}).get("trigger_mode") or "") == "auto_and_manual"
    assert str((by_scene.get("paper_trading_window") or {}).get("trigger_mode") or "") == "auto_and_manual"


def test_generate_cloud_review_payload_training_post_eval_prefers_mainline_batch_over_evidence_latest(
    tmp_path: Path,
) -> None:
    input_root = tmp_path / "runtime_data"
    output_root = tmp_path / "runtime_data" / "test"
    prompt_path = tmp_path / "config" / "prompts" / "cloud_review_reasoning_v1.json"

    seed_training_post_eval_cloud_review_inputs(input_root)
    write_cloud_review_prompt(prompt_path)
    write_json(
        input_root / "tmp" / "rl_training_batch_last.json",
        {
            "status": "finished",
            "batch_id": "evidence-batch",
            "mode": "formal",
            "trader_types": ["explorer"],
            "results_by_trader_type": {
                "explorer": {
                    "planned": {"meta": {"request_purpose": "explorer_same_day_current_formal_baseline_evidence"}},
                    "result": {},
                }
            },
        },
    )
    write_json(
        input_root / "tmp" / "rl_training_batch" / "mainline-batch.json",
        {
            "status": "finished",
            "batch_id": "mainline-batch",
            "mode": "formal",
            "trader_types": ["stable"],
            "results_by_trader_type": {
                "stable": {
                    "status": "done",
                    "planned": {"meta": {"request_purpose": "periodic_scratch_challenger"}},
                    "result": {},
                }
            },
        },
    )

    payload = _CheckedJson(
        generate_cloud_review_payload(
            input_root=input_root,
            output_root=output_root,
            prompt_path=prompt_path,
            review_scene="training_post_eval",
            producer_task_type="training_post_eval",
            write=False,
        )
    )

    target = payload["scene_context"]["training_review_target"]
    assert target["source_boundary"] == "formal_training_batch_latest"
    assert target["source_path"].endswith("runtime_data/tmp/rl_training_batch/mainline-batch.json")
