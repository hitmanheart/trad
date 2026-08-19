"""
文件路径：tests/unit/zservices/test_offline_eval_history_source_policy.py
文件名：test_offline_eval_history_source_policy.py
文件职责：保护离线评估产物身份在加载边界的统一判定和兼容降级语义。
"""

from __future__ import annotations


def test_policy_raw_target_wins_over_reused_formal_plan_root() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        classify_offline_eval_history_source,
    )

    result = classify_offline_eval_history_source(
        {
            "inputs": {
                "plan_root": "reports/trader_plans",
                "evaluation_target_source": "policy_raw_seat_local",
                "alignment_mode": "formal-current",
                "runtime_channel": "research_current_incumbents_policy_raw_fair25d",
            }
        }
    )

    assert result["artifact_identity"] == "research_policy_raw_protected"
    assert result["formal_like"] is False
    assert result["source_lane"] == "research_fair25d_policy_raw"


def test_non_official_runtime_channel_is_research_even_with_formal_target() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        classify_offline_eval_history_source,
    )

    result = classify_offline_eval_history_source(
        {
            "inputs": {
                "plan_root": "reports/trader_plans",
                "evaluation_target_source": "formal_current",
                "alignment_mode": "formal-current",
                "runtime_channel": "research_current_incumbents_formal_current",
            }
        }
    )

    assert result["artifact_identity"] == "research_formal_current_protected"
    assert result["formal_like"] is False


def test_new_resolver_does_not_assume_formal_history_without_identity() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_identity,
    )

    result = resolve_offline_eval_artifact_identity(
        {"inputs": {"evidence_mode": "real_weekly"}}
    )

    assert result["artifact_identity"] == "legacy_compat_unknown"
    assert "source_lane" not in result
    assert "formal_like" not in result


def test_legacy_classifier_keeps_old_history_adapter_only() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        classify_offline_eval_history_source,
    )

    result = classify_offline_eval_history_source(
        {"inputs": {"evidence_mode": "real_weekly"}}
    )

    assert result["artifact_identity"] == "legacy_official_assumed"
    assert result["source_lane"] == "legacy_official_assumed"
    assert result["formal_like"] is True
    assert result["identity_source"] == "compatibility_adapter"


def test_explicit_official_plan_root_remains_formal_history() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        classify_offline_eval_history_source,
    )

    result = classify_offline_eval_history_source(
        {
            "inputs": {
                "plan_root": "reports/trader_plans",
                "evidence_mode": "replay_weekly",
                "runtime_channel": "official",
            }
        }
    )

    assert result["artifact_identity"] == "formal_official_historical"
    assert result["formal_like"] is True


def test_isolated_replay_plan_root_is_research_when_old_report_lacks_target() -> None:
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

    assert result["artifact_identity"] == "research_scoped"
    assert "source_lane" not in result
    assert "formal_like" not in result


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
