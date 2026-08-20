"""
文件路径：tests/unit/zservices/test_offline_eval_history_source_policy.py
文件名：test_offline_eval_history_source_policy.py
文件职责：保护离线评估产物身份在加载边界的统一判定和缺失降级语义。
"""

from __future__ import annotations


def test_writer_stamps_policy_raw_over_reused_formal_plan_root() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )

    result = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}},
        evaluation_target_source="policy_raw_seat_local",
        alignment_mode="formal-current",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
    )

    inputs = result["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["artifact_identity"] == "research_policy_raw_protected"


def test_writer_stamps_non_official_channel_as_research_with_formal_target() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )

    result = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}},
        evaluation_target_source="formal_current",
        alignment_mode="formal-current",
        runtime_channel="research_current_incumbents_formal_current",
    )

    inputs = result["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["artifact_identity"] == "research_formal_current_protected"


def test_resolver_does_not_assume_formal_history_without_identity() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity(
        {"inputs": {"evidence_mode": "real_weekly"}}
    )

    assert result["artifact_identity"] == "unknown_unclassified"
    assert result["reason"] == "missing_artifact_identity"


def test_missing_identity_is_not_assumed_formal() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        is_formal_artifact_identity,
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity({"inputs": {"evidence_mode": "real_weekly"}})

    assert result["artifact_identity"] == "unknown_unclassified"
    assert is_formal_artifact_identity(result["artifact_identity"]) is False


def test_formal_plan_root_without_identity_is_not_formal_history() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        is_formal_artifact_identity,
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity(
        {
            "inputs": {
                "plan_root": "reports/trader_plans",
                "evidence_mode": "replay_weekly",
                "runtime_channel": "official",
            }
        }
    )

    assert result["artifact_identity"] == "unknown_unclassified"
    assert is_formal_artifact_identity(result["artifact_identity"]) is False


def test_explicit_identity_is_the_only_business_identity() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity(
        {
            "inputs": {
                "artifact_identity": "research_sandbox",
                "plan_root": "reports/trader_plans",
                "runtime_channel": "official",
            }
        }
    )

    assert result["artifact_identity"] == "research_sandbox"
    assert result["identity_source"] == "artifact_identity"


def test_isolated_replay_plan_root_without_identity_is_unclassified() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity(
        {
            "inputs": {
                "plan_root": (
                    "runtime_data/production_aligned_replay_generated_plans__"
                    "research_current_incumbents_policy_raw_fair25d/run"
                ),
                "evidence_mode": "production_aligned_replay",
                "alignment_mode": "formal-current",
            }
        }
    )

    assert result["artifact_identity"] == "unknown_unclassified"


def test_new_replay_scorecard_persists_resolved_identity() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )

    result = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}},
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        alignment_mode="formal-current",
    )

    inputs = result["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["artifact_identity"] == "research_policy_raw_protected"


def test_new_official_scorecard_persists_formal_identity() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )

    result = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}},
        evaluation_target_source="formal_current",
        runtime_channel="official",
        alignment_mode="formal-current",
    )

    inputs = result["inputs"]
    assert isinstance(inputs, dict)
    assert inputs["artifact_identity"] == "formal_official_historical"
