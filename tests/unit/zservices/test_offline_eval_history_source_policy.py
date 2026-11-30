"""
文件路径：tests/unit/zservices/test_offline_eval_history_source_policy.py
文件名：test_offline_eval_history_source_policy.py
文件职责：保护离线评估产物身份在加载边界的统一判定和缺失降级语义。
"""

from __future__ import annotations

import json
from pathlib import Path


def test_resolver_prefers_replay_scorecard_snapshot_over_history_directory(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_path,
    )

    history_dir = tmp_path / "offline_eval_reports"
    history_dir.mkdir()
    scorecard_path = tmp_path / "research_snapshot.json"
    scorecard_path.write_text(
        json.dumps({"inputs": {"artifact_identity": "research_policy_raw_protected"}}),
        encoding="utf-8",
    )

    resolved, payload, view = resolve_offline_eval_artifact_path(
        {
            "history": str(history_dir),
            "research_snapshot": str(scorecard_path),
        },
        view="active",
    )

    assert resolved == str(scorecard_path)
    assert payload["inputs"] == {"artifact_identity": "research_policy_raw_protected"}
    assert view["status"] == "ok"


def test_bulk_history_reader_is_explicit_and_preserves_source_path(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        iter_offline_eval_history_reports,
    )

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / "2026-10-30_a_trading_plan_offline_eval.json").write_text(
        json.dumps({"inputs": {"artifact_identity": "formal_official_historical"}, "results": {}}),
        encoding="utf-8",
    )
    (history_dir / "ignored.txt").write_text("not json", encoding="utf-8")

    reports = iter_offline_eval_history_reports(history_dir)

    assert len(reports) == 1
    assert reports[0]["results"] == {}
    assert reports[0]["_path"].endswith("2026-10-30_a_trading_plan_offline_eval.json")


def test_bulk_history_reader_does_not_infer_identity_from_filename(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        iter_offline_eval_history_reports,
        resolve_offline_eval_artifact_identity,
    )

    history_dir = tmp_path / "history"
    history_dir.mkdir()
    (history_dir / "2026-10-30_formal_trading_plan_offline_eval.json").write_text(
        json.dumps({"results": {}}),
        encoding="utf-8",
    )

    report = iter_offline_eval_history_reports(history_dir)[0]

    assert resolve_offline_eval_artifact_identity(report)["artifact_identity"] == "unknown_unclassified"


def test_research_snapshot_path_is_included_before_scorecard_digest(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )
    from zservices.trading.production_aligned_replay_service import (
        _research_offline_eval_snapshot_path,
        _write_research_offline_eval_snapshot,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    path = _research_offline_eval_snapshot_path(
        history_dir=tmp_path,
        window_end="2026-10-30",
        request_fingerprint="fingerprint",
        run_id="run",
    )
    report = {
        "inputs": {"plan_root": "reports/trader_plans"},
        "results": {"stable__25": {"net_return": 0.1}},
        "artifacts": {"research_snapshot": str(path).replace("\\", "/")},
    }
    stamped = stamp_offline_eval_artifact_identity(
        report,
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        alignment_mode="formal-current",
    )

    _write_research_offline_eval_snapshot(
        report=stamped,
        history_dir=tmp_path,
        window_end="2026-10-30",
        request_fingerprint="fingerprint",
        run_id="run",
    )
    persisted = json.loads(path.read_text(encoding="utf-8"))

    assert weights._validate_optional_report_content_identity(persisted)["status"] == "ok"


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


def test_repeated_stamping_ignores_derived_provenance() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    report = {"inputs": {"plan_root": "runtime_data/research"}, "results": {}}
    stamped = stamp_offline_eval_artifact_identity(
        report,
        evaluation_target_source="policy_raw_seat_local",
        alignment_mode="formal-current",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        provenance_context={"run_id": "run-1"},
    )
    restamped = stamp_offline_eval_artifact_identity(
        stamped,
        evaluation_target_source="policy_raw_seat_local",
        alignment_mode="formal-current",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        provenance_context={"run_id": "run-1"},
    )

    first_digest = stamped["artifacts"]["report_content_identity"]["content_digest"]
    second_digest = restamped["artifacts"]["report_content_identity"]["content_digest"]
    assert second_digest == first_digest
    without_derived_provenance = dict(restamped)
    without_derived_provenance.pop("report_provenance", None)
    assert weights._validate_optional_report_content_identity(without_derived_provenance)["status"] == "ok"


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


def test_active_and_history_views_are_explicit_and_disjoint_for_unknown_payload() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_view,
    )

    active = resolve_offline_eval_artifact_view(
        {"inputs": {"artifact_identity": "research_policy_raw_protected"}},
        view="active",
    )
    history = resolve_offline_eval_artifact_view(
        {"inputs": {"artifact_identity": "formal_official_historical"}},
        view="active",
    )
    unknown = resolve_offline_eval_artifact_view(
        {"inputs": {}},
        view="history",
    )
    assert active["status"] == "ok"
    assert history["status"] == "unavailable"
    assert unknown["status"] == "unavailable"


def test_scorecard_path_reader_prefers_active_snapshot_and_history_view(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_path,
    )

    snapshot = tmp_path / "research_snapshot.json"
    history = tmp_path / "history.json"
    snapshot.write_text(
        json.dumps({"inputs": {"artifact_identity": "research_policy_raw_protected"}}),
        encoding="utf-8",
    )
    history.write_text(
        json.dumps({"inputs": {"artifact_identity": "formal_official_historical"}}),
        encoding="utf-8",
    )
    artifacts = {"research_snapshot": str(snapshot), "history": str(history)}
    active_path, _, active_view = resolve_offline_eval_artifact_path(artifacts, view="active")
    history_path, _, history_view = resolve_offline_eval_artifact_path(artifacts, view="history")
    assert active_path == str(snapshot)
    assert history_path == str(history)
    assert active_view["status"] == "ok"
    assert history_view["status"] == "ok"


def test_active_view_does_not_promote_history_path(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_path,
    )

    history = tmp_path / "history.json"
    history.write_text(
        json.dumps({"inputs": {"artifact_identity": "research_policy_raw_protected"}}),
        encoding="utf-8",
    )

    path, report, result = resolve_offline_eval_artifact_path(
        {"history": str(history)},
        view="active",
    )

    assert path == ""
    assert report == {}
    assert result["reason"] == "offline_eval_artifact_for_view_missing"


def test_invalid_view_fails_closed() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        resolve_offline_eval_artifact_path,
    )

    path, report, result = resolve_offline_eval_artifact_path({}, view="current")

    assert path == ""
    assert report == {}
    assert result["status"] == "invalid"
    assert result["reason"] == "offline_eval_artifact_view_invalid"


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


def test_new_scorecard_content_identity_round_trip_and_tamper_detection() -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    report = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}, "results": {"stable__25": {"net_return": 0.1}}},
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        alignment_mode="formal-current",
    )
    assert weights._validate_optional_report_content_identity(report)["status"] == "ok"

    tampered = {**report, "results": {"stable__25": {"net_return": 0.2}}}
    assert (
        weights._validate_optional_report_content_identity(tampered)["reason"]
        == "report_content_identity_digest_mismatch"
    )


def test_replay_scorecard_provenance_projects_parent_identity(tmp_path: Path) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        build_report_provenance,
        stamp_offline_eval_artifact_identity,
        validate_report_provenance,
    )
    from zservices.trading.production_aligned_replay_service import (
        _load_current_incumbents_snapshot_override,
    )

    snapshot_path = tmp_path / "frozen.json"
    snapshot_path.write_text(
        '{"rl_incumbents":{"stable":{"run_id":"稳健模型"}}}', encoding="utf-8"
    )
    snapshot, snapshot_diag = _load_current_incumbents_snapshot_override(
        override_path=str(snapshot_path), runtime_channel="research_current_incumbents_policy_raw_fair25d",
    )
    assert snapshot is not None

    parent = {
        "run_id": "parent-run",
        "trace_id": "parent-trace",
        "request_fingerprint": "parent-fingerprint",
        "runtime_channel": "research_current_incumbents_policy_raw_fair25d",
        "alignment_mode": "formal-current",
        "generated_at": "2026-11-03T23:12:35Z",
        "artifacts": {"report_content_identity": {"content_digest": "parent-content"}},
        "request": {
            "evaluation_target_source": "policy_raw_seat_local",
            "runtime_channel": "research_current_incumbents_policy_raw_fair25d",
            "evaluation_window_end": "2026-10-30",
            "selector_snapshot_content_digest": "selector-digest",
            "account_seed_content_digest": "account-digest",
            "account_seed_contract_version": "seed-v2",
            "trader_rl_serving_registry_override_digest": "policy-digest",
            "current_incumbents_snapshot_override_digest": snapshot_diag["content_digest"],
            "shared_execution_condition_identity": {
                "execution_semantics": "named_seat_t1_open_paper_venue_v1",
                "commission": 0.0003,
                "slippage": 0.001,
                "cost_model_id": "cost-v1",
                "evaluation_policy_config_snapshot": {"config_sha256": "policy-digest"},
            },
        },
        "results": {
            "current_incumbents_snapshot": snapshot,
            "lane_comparability_evidence": {
                "actual_execution_alignment": {
                    "execution_semantics": "named_seat_t1_open_paper_venue_v1",
                    "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                }
            }
        },
    }
    parent_provenance = build_report_provenance(parent)
    assert validate_report_provenance({**parent, "report_provenance": parent_provenance})["status"] == "ok"
    assert validate_report_provenance({
        **parent,
        "results": {**parent["results"], "current_incumbents_snapshot": {"rl_incumbents": {}}},
        "report_provenance": parent_provenance,
    })["reason"] == "report_provenance_model_content_digest_mismatch"
    scorecard = stamp_offline_eval_artifact_identity(
        {
            "run_id": "scorecard-run",
            "trace_id": "scorecard-trace",
            "generated_at": "2026-11-03T23:12:35Z",
            "window_end": "2026-10-30",
            "inputs": {"plan_root": "runtime_data/replay"},
            "results": {},
            "artifacts": {},
        },
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        alignment_mode="formal-current",
        provenance_context=parent,
    )

    provenance = scorecard["report_provenance"]
    assert isinstance(provenance, dict)
    assert provenance["status"] == "ok"
    assert provenance["lane"] == "policy_raw_seat_local"
    assert provenance["request_fingerprint"] == "parent-fingerprint"
    assert provenance["model_content_digest"] == parent_provenance["model_content_digest"]
    assert provenance["execution_identity"]["execution_identity_scopes"] == [
        "named_seat_execution_input_sha256_v2"
    ]
    assert validate_report_provenance(scorecard)["status"] == "ok"

    tampered = {**scorecard, "report_provenance": {**provenance, "lane": "formal_current"}}
    assert validate_report_provenance(tampered)["reason"] == "report_provenance_lane_mismatch"


def test_parent_replay_binds_new_scorecard_identity_and_keeps_legacy_pair(monkeypatch) -> None:
    from zservices.trading.offline_eval_history_source_policy import (
        stamp_offline_eval_artifact_identity,
    )
    from zservices.trading.trading_plan_generation_service_modules import (
        trading_plan_generation_service_arbitration_weights as weights,
    )

    legacy = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={},
        scorecard_payload={"results": {}},
    )
    assert legacy["status"] == "legacy"

    scorecard = stamp_offline_eval_artifact_identity(
        {"inputs": {"plan_root": "reports/trader_plans"}, "results": {}},
        evaluation_target_source="policy_raw_seat_local",
        runtime_channel="research_current_incumbents_policy_raw_fair25d",
        alignment_mode="formal-current",
    )
    scorecard_artifacts = scorecard["artifacts"]
    assert isinstance(scorecard_artifacts, dict)
    identity = scorecard_artifacts["report_content_identity"]
    assert isinstance(identity, dict)
    monkeypatch.setattr(
        weights,
        "_validate_optional_report_content_identity",
        lambda _payload: {
            "status": "ok",
            "identity_scope": identity["identity_scope"],
            "report_revision": identity["report_revision"],
            "content_digest": identity["content_digest"],
        },
    )
    parent = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={"report_content_identity": identity},
        scorecard_payload=scorecard,
    )
    assert parent["status"] == "ok"

    provenance = {
        "schema_version": "replay_report_provenance_v1",
        "status": "ok",
        "channel": "research_current_incumbents_policy_raw_fair25d",
        "lane": "policy_raw_seat_local",
        "window_end": "2026-11-03",
        "request_fingerprint": "request-fingerprint",
        "selector_content_digest": "selector-digest",
        "policy_content_digest": "policy-digest",
        "model_content_digest": "model-digest",
        "account_seed_content_digest": "account-digest",
        "account_seed_contract_version": "seed-v2",
        "cost_profile": {"commission": 0.0003, "slippage": 0.001, "cost_model_id": "cost-v1"},
        "execution_identity": {
            "execution_semantics": "named_seat_t1_open_paper_venue_v1",
            "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
        },
        "run_id": "scorecard-run",
        "parent_run_id": "parent-run",
    }
    child_with_provenance = {**scorecard, "report_provenance": provenance}
    parent_report = {
        "report_provenance": {**provenance, "run_id": "parent-run", "parent_run_id": ""}
    }
    parent = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={
            "report_content_identity": identity,
            "report_provenance": parent_report["report_provenance"],
        },
        scorecard_payload=child_with_provenance,
        parent_report=parent_report,
    )
    assert parent["status"] == "ok"

    provenance_missing_on_child = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={
            "report_content_identity": identity,
            "report_provenance": parent_report["report_provenance"],
        },
        scorecard_payload=scorecard,
        parent_report=parent_report,
    )
    assert provenance_missing_on_child["reason"] == "research_fair25d_scorecard_provenance_mismatch"

    mismatched_window = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={
            "report_content_identity": identity,
            "report_provenance": parent_report["report_provenance"],
        },
        scorecard_payload={
            **child_with_provenance,
            "report_provenance": {**provenance, "window_end": "2026-11-04"},
        },
        parent_report=parent_report,
    )
    assert mismatched_window["reason"] == "research_fair25d_scorecard_provenance_mismatch"

    mismatched_parent_run = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={
            "report_content_identity": identity,
            "report_provenance": parent_report["report_provenance"],
        },
        scorecard_payload={
            **child_with_provenance,
            "report_provenance": {**provenance, "parent_run_id": "other-parent"},
        },
        parent_report=parent_report,
    )
    assert mismatched_parent_run["reason"] == "research_fair25d_scorecard_parent_run_mismatch"

    mismatched = weights._validate_parent_scorecard_content_identity(
        parent_artifacts={"report_content_identity": {**identity, "content_digest": "0" * 64}},
        scorecard_payload=scorecard,
    )
    assert mismatched["reason"] == "research_fair25d_scorecard_parent_identity_mismatch"
