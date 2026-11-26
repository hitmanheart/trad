"""
文件路径：tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py
文件名：test_rl_training_eval_alignment_bridge.py
文件职责：验证 RL 训练后 compare summary / manifest metadata 已显式留痕评估尺桥接状态，避免把 SB3 rollout 结果误读成正式真钱等价证据。
"""

from __future__ import annotations

import hashlib
import json
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast, get_type_hints

import pandas as pd
import pytest

import zservices.training.rl_training_runtime_eval_flow_helpers as eval_flow_helpers
from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_SECTOR_CALIBRATION_BINDING_VERSION,
    RL_SERVING_DATE_SEMANTICS,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from tests.unit.zservices.market_env_training_runtime_test_helpers import install_market_env_test_calendar
from tools.show_rl_training_batch_summary import _load_formal_current_compare_summary
from zservices.trading.named_seat_order_execution import (
    NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2,
    NAMED_SEAT_EXECUTION_SEMANTICS,
)
from zservices.trading.production_aligned_replay_account_timeline import (
    ROLLING_RESEARCH_SEED_SOURCE,
)
from zservices.training.rl_training_runtime_eval_diagnostics import (
    _build_post_eval_gate_and_compare_payloads,
)
from zservices.training.rl_training_runtime_eval_flow_helpers import (
    _apply_temporal_oos_qualification,
    _build_formal_reference_compare_summary,
    _build_formal_reference_eval_sidecar_contract,
    _build_policy_raw_compare_sidecar_contract,
    _evaluate_policy_raw_promotion_decision,
    _execute_formal_reference_eval_sidecar,
    _execute_policy_raw_compare_sidecar,
    _resolve_formal_reference_trading_days,
    _validate_formal_reference_paired_input_digests,
    _validate_policy_raw_candidate_manifest_ready,
    build_policy_raw_oos_recheck_request,
)
from zservices.training.rl_training_runtime_metadata import (
    _apply_completed_manifest_metadata,
    _build_artifact_save_metadata_payload,
    _extract_evaluation_alignment_metadata,
)
from zservices.training.rl_training_runtime_promotion import (
    _build_eval_compare_summary,
    _evaluate_promotion_decision,
    _evaluate_registry_write_gate,
    _resolve_sector_calibration_temporal_status,
)
from zservices.training.rl_training_runtime_schedule import (
    build_policy_raw_qualification_facts,
    resolve_policy_raw_execution_condition_digest,
)


def _fair25_days(window_end: str) -> list[str]:
    end_day = date.fromisoformat(str(window_end))
    return [(end_day - timedelta(days=offset)).isoformat() for offset in range(24, -1, -1)]


def _attach_canonical_policy_raw_qualification(
    compare: dict[str, object], *, promotion_metric_scope: str = "recent_fair25d",
) -> dict[str, object]:
    """Build the current single qualification fact for downstream gate fixtures."""
    compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
        challenger_fairness={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "temporal_oos_qualification": {
                "status": "ok",
                "can_be_used_for_replace_decision": True,
                "challenger_training_as_of_date": "2026-07-16",
                "compare_window_start": "2026-07-17",
                "compare_window_end": "2026-08-20",
            },
        },
        incumbent_fairness={"status": "ok", "can_be_used_for_replace_decision": True},
        promotion_metric_scope=promotion_metric_scope,
        recent_fair25d_status="ok" if promotion_metric_scope == "recent_fair25d" else "unavailable",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )
    return compare


@pytest.mark.parametrize("missing", ["", "manifest", "trend_model", "bad_sha", "missing_path", "bad_size"])
@pytest.mark.parametrize("producer", ["snapshot_lineage", "training_runtime"])
def test_frozen_selector_lineage_reaches_replay_identity_consumer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str, producer: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as replay, stock_selection_snapshot_replay_service as selector

    monkeypatch.chdir(tmp_path)
    traders = ("stable", "trend", "opportunistic", "explorer")
    manifest = tmp_path / "selector_manifest.json"
    manifest.write_text('{"version":"frozen"}', encoding="utf-8")
    challenger_manifest = tmp_path / "candidate_manifest.json"
    challenger_manifest.write_text(
        json.dumps(
            {
                "run_id": "candidate-run",
                "trader_type": "trend",
                "as_of_date": "2026-10-16",
                "stages": {"artifact": {"artifact_id": "trend_incumbent"}},
            }
        ),
        encoding="utf-8",
    )
    paths = {}
    incumbents = {}
    for trader in traders:
        model = tmp_path / f"{trader}_selector.txt"
        model.write_text(f"frozen-{trader}", encoding="utf-8")
        paths[trader] = str(model)
        artifact = f"{trader}_incumbent"
        model_dir = tmp_path / "models/models"
        metadata_dir = tmp_path / "models/metadata"
        model_dir.mkdir(parents=True, exist_ok=True)
        metadata_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / f"{artifact}.zip").write_bytes(b"model-fixture")
        (metadata_dir / f"{artifact}.json").write_text("{}", encoding="utf-8")
        incumbents[trader] = {
            "artifact_id": artifact, "manifest_path": str(manifest),
            "run_id": f"{trader}-run", "signature": {"observation": "v11"},
        }
    (metadata_dir / "trend_incumbent.json").write_text(
        json.dumps(
            {
                "run_id": "candidate-run",
                "trader_type": "trend",
                "as_of_date": "2026-10-16",
                "model_id": "trend_incumbent",
            }
        ),
        encoding="utf-8",
    )
    lineage = selector._selector_lineage_from_context(cast(selector._SelectionRunnerContext, SimpleNamespace(
        selector_config={"lgbm_ranker_model_paths": paths, "manifest_path": str(manifest)},
        selector_version_id="selector-frozen", candidate_generation_config_override={"config_version_id": "candidate-v1"},
    )))
    frozen = lineage["selector_replay_identity"]
    assert isinstance(frozen, dict)
    if producer == "training_runtime":
        from zservices.training import rl_training_runtime_data as training_data

        current = {"version_id": "selector-frozen", "config": {"lgbm_ranker_model_paths": paths},
                   "metadata": {"manifest_path": str(manifest)}}
        monkeypatch.setattr(
            "zservices.trading.stock_selector_config_registry.get_stock_selector_config_registry",
            lambda bootstrap=False: SimpleNamespace(get_current=lambda env_tag: current),
        )
        monkeypatch.setattr(
            "zservices.trading.candidate_generation_config.index_service.load_effective_candidate_generation_config_readonly",
            lambda config, env_tag: ({"config_version_id": "candidate-v1"}, "candidate-v1"),
        )
        frozen = training_data._build_selector_replay_identity(
            runtime_dir=tmp_path / "runtime_data", required_traders=list(traders),
            candidate_snapshot_facts={"candidate_stock_selector_version_id": "selector-frozen",
                                      "candidate_generation_version_id": "candidate-v1"},
        )
    assert frozen["status"] == "ready"
    if missing == "manifest":
        frozen["selector_manifest_content_identity"] = {}
    elif missing == "trend_model":
        identities = frozen["model_content_identities_by_trader"]
        assert isinstance(identities, dict)
        identities["trend"] = {}
    elif missing:
        identity = frozen["selector_manifest_content_identity"]
        assert isinstance(identity, dict)
        if missing == "bad_sha":
            identity["sha256"] = "invalid"
        elif missing == "missing_path":
            identity.pop("relative_path", None)
            identity.pop("path", None)
        else:
            identity["size_bytes"] = True
    # Identity conversion must use frozen facts, even if live files later change.
    manifest.write_text('{"version":"changed-live"}', encoding="utf-8")
    Path(paths["trend"]).write_text("changed-live-model", encoding="utf-8")
    monkeypatch.setattr(replay, "_build_stock_selector_snapshot", lambda: pytest.fail("must not read live registry"))
    sidecar = tmp_path / "sidecar"
    sidecar.mkdir()
    incumbent_path, challenger_path = eval_flow_helpers._build_formal_reference_lane_identity_snapshots(
        sidecar_dir=sidecar, trader_type="trend", run_id="candidate-run",
        artifact_id="trend_incumbent", as_of_date="2026-10-16",
        compatibility_signature={"observation": "v11"}, expected_traders=traders,
        frozen_incumbent_registry_payload={"incumbents": incumbents},
        expected_stock_selector_version_id="selector-frozen",
        expected_stock_selector_model_path_by_trader=paths,
        challenger_manifest_path=challenger_manifest, selector_replay_identity=frozen,
    )
    for path in (incumbent_path, challenger_path):
        snapshot, _ = replay._load_current_incumbents_snapshot_override(
            override_path=str(path), runtime_channel="research_selector_contract",
        )
        assert isinstance(snapshot, dict)
        issues = replay._validate_current_incumbents(snapshot)
        if missing:
            assert any("stock_selector" in issue for issue in issues)
            if missing == "trend_model":
                assert "stock_selector_model_content_identity_missing:trend" in issues
        else:
            assert set(issues) == {
                "stock_selector_manifest_content_identity:content_changed",
                "stock_selector_model_content_identity:trend:content_changed",
            }
            selector_snapshot = snapshot["stock_selector"]
            assert isinstance(selector_snapshot, dict)
            assert selector_snapshot["model_paths"] == paths
            assert selector_snapshot["model_path_by_trader"] == paths
            projected = selector_snapshot["manifest_content_identity"]
            assert isinstance(projected, dict)
            assert projected["content_digest"] == hashlib.sha256(b'{"version":"frozen"}').hexdigest()
            assert projected["path"] == str(manifest)
            model_identities = selector_snapshot["model_content_identities_by_trader"]
            assert isinstance(model_identities, dict)
            trend_identity = model_identities["trend"]
            assert isinstance(trend_identity, dict)
            assert trend_identity["content_digest"] == hashlib.sha256(b"frozen-trend").hexdigest()


def test_formal_reference_reuses_cross_seed_selector_snapshot_without_rebuild(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading.production_aligned_replay_service import _content_digest_for_file_set

    runtime_dir = tmp_path / "runtime_data"
    prior_run = runtime_dir / "training_runs" / "seed1"
    prior_policy_root = prior_run / "policy_raw_compare"
    snapshot_root = prior_policy_root / "current_selector_snapshot_history" / "frozen"
    snapshot_root.mkdir(parents=True)
    snapshot_file = snapshot_root / "2026-08-20_stock_selection_by_trader.json"
    snapshot_file.write_text("{}\n", encoding="utf-8")
    prior_manifest = prior_run / "manifest.json"
    prior_manifest.write_text("{}\n", encoding="utf-8")
    digest = _content_digest_for_file_set(
        root=snapshot_root,
        pattern="*_stock_selection_by_trader.json",
        source_kind="selector_snapshot_root",
        ignored_json_keys=frozenset({"generated_at", "trace_id"}),
        relative_paths=["2026-08-20_stock_selection_by_trader.json"],
    )["content_digest"]
    candidate_path = runtime_dir / "candidate.json"
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_path.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_validate_formal_reference_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "stock_selector_version_id": "selector-v1",
            "stock_selector_model_path_by_trader": {},
        },
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        lambda **_: pytest.fail("cross-seed selector root must be reused read-only"),
    )
    original_resolve_existing_path = eval_flow_helpers._resolve_existing_path
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_existing_path",
        lambda value: prior_manifest
        if str(value) == str(prior_manifest)
        else original_resolve_existing_path(value),
    )
    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=runtime_dir,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str(snapshot_root),
        },
        trading_days=["2026-08-20"],
        isolated_snapshot_root=tmp_path / "seed2-rebuild",
        trader_type="trend",
        relative_cross_seed_prior={
            "manifest_path": str(prior_manifest),
            "policy_raw_compare": {
                "replay_report": {
                    "request": {"snapshot_root": str(snapshot_root)},
                    "results": {
                        "frozen_replay_input_digests": {
                            "selector_snapshot": {"content_digest": digest},
                        },
                    },
                },
            },
        },
    )
    assert result["status"] == "ok"
    assert result["source"] == "cross_seed_prior_selector_snapshot_reuse"
    assert result["snapshot_root"] == str(snapshot_root.resolve())
    assert result["content_digest"] == digest

    monkeypatch.setattr(
        eval_flow_helpers, "_resolve_recent_fair25d_request_window",
        lambda **_: eval_flow_helpers.RecentFair25dWindow(("2026-08-20",), {}),
    )
    monkeypatch.setattr(eval_flow_helpers, "market_env_versions_available_at_cutoff", lambda **_: True)
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_training_setup_helpers._load_replay_serving_input_profile",
        lambda **_: ({}, {}),
    )
    snapshot_file.write_text('{"changed":true}\n', encoding="utf-8")
    reason, window = eval_flow_helpers.prepare_formal_repeat_recent_fair25d_window(
        metadata={
            "promotion_metric_scope": "recent_fair25d", "schedule_mode": "formal",
            "formal_repeat_confirmation_required": True, "formal_repeat_promotion_final": True,
            "frozen_incumbent_registry_path": str(runtime_dir / "registry.json"),
            "formal_candidate_snapshot_binding": {
                "status": "required", "candidate_snapshot_path": str(candidate_path),
                "expected_stock_selector_version_id": "selector-v1", "source_snapshot_root": str(snapshot_root),
            },
            "relative_cross_seed_prior": {
                "manifest_path": str(prior_manifest),
                "policy_raw_compare": {"replay_report": {
                    "request": {"snapshot_root": str(snapshot_root)},
                    "results": {"frozen_replay_input_digests": {"selector_snapshot": {"content_digest": digest}}},
                }},
            },
        },
        trader_type="trend", challenger_market_env_enabled=False, runtime_dir=runtime_dir,
    )
    assert window is None
    assert reason == "formal_cross_seed_selector_snapshot_digest_mismatch"


def _fair_replay_days(window_end: str) -> list[str]:
    evaluation_days = _fair25_days(window_end)
    preroll_day = (date.fromisoformat(evaluation_days[0]) - timedelta(days=1)).isoformat()
    return [preroll_day, *evaluation_days]


@pytest.mark.parametrize("exact_index_present", [False, True])
def test_recent_fair25d_reads_iofast_market_snapshot_before_training(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, exact_index_present: bool,
) -> None:
    from config import path_manager
    from zservices.training import rl_training_runtime_training_setup_helpers as setup

    end = "2026-08-20"
    days = tuple(_fair_replay_days(end))
    for relative_path in (
        "raw/stock/stock_daily/daily/20260820_stock_daily.csv",
        "raw/index/daily/20260821_index_daily.csv",
    ):
        path = tmp_path / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("trade_date\n" + path.name[:8] + "\n", encoding="utf-8")
    if exact_index_present:
        (tmp_path / "raw/index/daily/20260820_index_daily.csv").write_text(
            "trade_date\n20260820\n", encoding="utf-8",
        )
    (tmp_path / ".trad_snapshot_generation.json").write_text(json.dumps({
        "schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
        "generation_id": "test-generation", "required_end_ymd": "20260821",
    }), encoding="utf-8")
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(path_manager, "get_path_manager", lambda: SimpleNamespace(get_data_dir=lambda: tmp_path))
    monkeypatch.setattr(
        eval_flow_helpers, "_resolve_recent_fair25d_request_window",
        lambda **_: eval_flow_helpers.RecentFair25dWindow(days, {}),
    )
    monkeypatch.setattr(setup, "_load_replay_serving_input_profile", lambda **_: ({}, {}))
    monkeypatch.setattr(eval_flow_helpers, "market_env_versions_available_at_cutoff", lambda **_: True)

    def next_preparation_step(**_: object) -> dict[str, object]:
        if not exact_index_present:
            pytest.fail("preparation continued without the exact-day index file")
        raise ValueError("next_preparation_step")

    monkeypatch.setattr(
        eval_flow_helpers, "build_replay_bound_market_env_identities_from_profiles", next_preparation_step,
    )
    reason, window = eval_flow_helpers.prepare_formal_repeat_recent_fair25d_window(
        metadata={
            "promotion_metric_scope": "recent_fair25d", "schedule_mode": "formal",
            "formal_repeat_confirmation_required": True, "frozen_incumbent_registry_path": "fixture.json",
        },
        trader_type="trend", challenger_market_env_enabled=False,
    )
    assert window is None
    assert reason == (
        "policy_raw_start_bound_market_env_unavailable:next_preparation_step"
        if exact_index_present else
        "policy_raw_start_snapshot_input_unavailable:policy_raw_snapshot_generation_coverage_missing"
    )


def _market_env_calendar_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, start: str, end: str,
) -> list[str]:
    """Give the facts fixture and real coverage validator the same test calendar."""
    return install_market_env_test_calendar(tmp_path, monkeypatch, start, end).strftime("%Y-%m-%d").tolist()


def _write_paired_raw_index(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, open_days: list[str],
) -> None:
    from config.path_manager import PathManager

    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    path = PathManager().get_data_dir("raw") / "index/daily/000001.SH_daily.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    close = [3000.0 + i for i in range(len(open_days))]
    pd.DataFrame({
        "trade_date": open_days,
        "open": close,
        "high": [price + 2.0 for price in close],
        "low": [price - 2.0 for price in close],
        "close": close,
        "volume": [1_000_000 + 1000 * i for i in range(len(open_days))],
    }).to_csv(path, index=False)


def _training_policy_snapshot():
    config = {"schema_version": 1, "stop_loss_policy": {"enabled": True}}
    encoded = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return {"schema_version": 1, "config": config, "config_sha256": hashlib.sha256(encoded).hexdigest()}


def _execution_condition_digest(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _snapshot_input_receipt(end: str, *, generation: str = "initial") -> dict[str, object]:
    expected = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"}
    body = {
        "schema_version": "trad_data_snapshot_input_receipt_v1",
        "coverage_start_date": "2020-01-01", "coverage_end_date": end,
        "files": [{"family": "snapshot_generation", "relative_path": ".trad_snapshot_generation.json",
                   "trade_date": "", "required_columns": [], "status": "ready",
                   "expected_json_values": expected, "observed_json_schema": expected,
                   "size_bytes": 100, "sha256": _execution_condition_digest(generation)}],
    }
    return {**body, "status": "ready", "issues": [], "file_count": 1,
            "content_digest": _execution_condition_digest(body)}


def _recent_fair25d_facts(training_date: str, start: str, end: str) -> dict[str, object]:
    """Return the minimal frozen freshness contract used by promotion fixtures."""
    return {
        "freshness_status": "ok",
        "preflight_status": "success",
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "latest_mature_trading_day": end,
        "evaluation_end": end,
        "evaluation_window_start": start,
        "training_as_of_date": training_date,
        "trading_day_lag": 0,
        "max_trading_day_lag": 3,
        "calendar_trading_days": [end],
        "temporal_status": (
            "research_current_overlap"
            if start <= training_date
            else "ok"
        ),
        "selection_policy": "pre_registered_single_candidate",
    }


def _policy_raw_temporal_summary(
    training_date: str,
    start: str,
    end: str,
    *,
    promotion_metric_scope: str = "post_training_oos",
) -> dict[str, object]:
    """Keep native RAW temporal evidence distinct from downstream diagnostics."""
    summary = {
        "evaluation_target_source": "policy_raw_seat_local",
        "policy_raw_execution_evidence": {"actual_execution_alignment": {
            "status": "ok", "checked_execution_day_count": 25,
            "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
        }, "replay_window_coverage_facts": {"can_be_used_for_replace_decision": True, "temporal_oos_qualification": {
            "status": "ok", "can_be_used_for_replace_decision": True,
            "challenger_training_as_of_date": training_date,
            "compare_window_start": start, "compare_window_end": end,
        }}},
    }
    if promotion_metric_scope == "recent_fair25d":
        summary["promotion_metric_scope_facts"] = _recent_fair25d_facts(training_date, start, end)
    return summary


def _paired_execution_evidence(case: str = "normal", *, incumbent: bool = False) -> dict[str, object]:
    days = _fair_replay_days("2026-06-22")
    from dataclasses import asdict

    from config.unified_schema import RiskManagementConfig
    risk_config = asdict(RiskManagementConfig())
    body: dict[str, object] = {
        "identity_version": "production_aligned_shared_execution_conditions_v1",
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "commission": 0.0003, "slippage": 0.001, "cost_model_id": "fixture_cost_v1",
        "calendar_digest": _execution_condition_digest(days), "expected_transition_count": 25,
        "evaluation_policy_config_snapshot": _training_policy_snapshot(),
        "evaluation_risk_config_snapshot": {"schema_version": 1, "config": risk_config,
                                            "config_sha256": _execution_condition_digest(risk_config)},
        "transition_market_identities": [{
            "plan_date": days[index], "execution_date": days[index + 1], "universe_count": 1,
            "universe_digest": _execution_condition_digest(["000001.SZ"]),
            "daily_digest": _execution_condition_digest({"open": 10.0 + index / 10}),
            "limit_digest": _execution_condition_digest({"up_limit": 11.0}),
            "suspend_digest": _execution_condition_digest([]),
            "calendar_digest": _execution_condition_digest(days[index:index + 2]),
        } for index in range(25)],
    }
    mutate = not incumbent or case == "both_bad_hash"
    if mutate and case in {"daily", "limit", "suspend", "calendar"}:
        transitions = body["transition_market_identities"]
        assert isinstance(transitions, list)
        transitions[0][f"{case}_digest"] = _execution_condition_digest({"changed": case})
    if mutate and case == "fee":
        body["commission"] = 0.0009
    identity = {**body, "status": "ok", "reasons": [], "facts_only": True,
                "content_digest": _execution_condition_digest(body)}
    assert resolve_policy_raw_execution_condition_digest(identity) == identity["content_digest"]
    if mutate and case in {"bad_hash", "both_bad_hash"}:
        identity["content_digest"] = "0" * 64
    if mutate and case == "missing":
        return {}
    alignment = {"status": "incomplete" if mutate and case == "actual_incomplete" else "ok",
                 "checked_execution_day_count": 24 if mutate and case == "actual_short" else 25,
                 "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"]}
    return {"shared_execution_condition_identity": identity, "actual_execution_alignment": alignment}


@pytest.mark.parametrize(
    "scopes",
    [["named_seat_execution_input_sha256_v1"],
     ["named_seat_execution_input_sha256_v1", "named_seat_execution_input_sha256_v2"],
     None],
)
def test_raw_paired_execution_rejects_legacy_or_mixed_identity_scopes(scopes) -> None:
    from copy import deepcopy

    from zservices.training.rl_training_runtime_schedule import (
        validate_policy_raw_paired_execution_conditions,
    )

    challenger = _paired_execution_evidence()
    incumbent = deepcopy(challenger)
    alignment = challenger["actual_execution_alignment"]
    assert isinstance(alignment, dict)
    alignment.pop("execution_identity_scopes", None)
    if scopes is not None:
        alignment["execution_identity_scopes"] = scopes
    result = validate_policy_raw_paired_execution_conditions(
        challenger=challenger,
        incumbent=incumbent,
    )
    assert result["status"] == "error"
    assert result["reason"] == "formal_reference_execution_identity_v2_required"


@pytest.mark.parametrize("version", [None, "", "legacy", "future"])
def test_quantity_contract_rejects_old_pair_and_seed_identity_even_with_valid_digest(version) -> None:
    from copy import deepcopy

    from zservices.training.rl_training_runtime_schedule import (
        extract_policy_raw_consensus_identity,
        validate_policy_raw_paired_execution_conditions,
    )

    current = _paired_execution_evidence()
    old = deepcopy(current)
    identity = old["shared_execution_condition_identity"]
    if version is None:
        identity.pop("buy_quantity_contract_version")
    else:
        identity["buy_quantity_contract_version"] = version
    identity["content_digest"] = _execution_condition_digest({
        key: value for key, value in identity.items()
        if key not in {"status", "reasons", "content_digest", "facts_only"}
    })
    assert resolve_policy_raw_execution_condition_digest(identity) == ""
    assert validate_policy_raw_paired_execution_conditions(challenger=old, incumbent=old)["status"] == "error"
    assert validate_policy_raw_paired_execution_conditions(challenger=current, incumbent=old)["status"] == "error"
    old_consensus = extract_policy_raw_consensus_identity({"policy_raw_compare": old})
    assert old_consensus["shared_execution_condition_content_digest"] == ""


def _formal_reference_window_fields(window_end: str) -> dict[str, object]:
    evaluation_days = _fair25_days(window_end)
    replay_days = _fair_replay_days(window_end)
    return {
        "start_date": replay_days[0],
        "end_date": evaluation_days[-1],
        "selected_trading_days": evaluation_days,
        "evaluation_trading_days": evaluation_days,
        "replay_trading_days": replay_days,
        "replay_preroll_date": replay_days[0],
        "evaluation_window_start": evaluation_days[0],
        "evaluation_window_end": evaluation_days[-1],
    }


def _prepared_training_identity(*, suspended: bool = False) -> dict[str, object]:
    from zservices.training.rl_training_runtime_tradability_helpers import build_training_tradability_identity
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        _build_symbol_frame_map_content_digest,
    )

    frames = {"000001.SZ": pd.DataFrame({"close": [10.0, 11.0]}, index=pd.date_range("2026-07-01", periods=2))}
    return {
        "contract_version": _PREPARED_FRAME_DIGEST_CONTRACT_VERSION,
        "execution_facts": build_training_tradability_identity({
            day: {"as_of_date": day, "suspended": ["000001.SZ"] if suspended else [], "stk_limit": {}}
            for day in ("20260701", "20260702")
        }),
        **{stage: _build_symbol_frame_map_content_digest(frames, stage=stage) for stage in ("stage1_broad", "stage2_fine")},
        "promotion_authority": "facts_only",
    }


def _paired_sector_calibration_identity() -> dict[str, object]:
    return {lane: {"trend": {"binding_version": "legacy_runtime_snapshot", "heat_strength_high": high,
                            "heat_strength_low": -0.2}} for lane, high in (("challenger", 0.3), ("incumbent", 0.2))}


def _paired_bound_market_env_identity(*, probability: float = 0.5) -> dict[str, object]:
    from zservices.training.rl_training_runtime_training_setup_helpers import _build_symbol_frame_map_content_digest

    frame = pd.DataFrame({"market_env_prob_trend_up": [probability]}, index=pd.to_datetime(["2026-07-16"]))
    return {
        lane: {"trend": {"model_version_id": f"market-{lane}", "index_symbol": "000001.SH",
                         "range_start": "2026-06-01", "range_end": "2026-08-20",
                         "frame": _build_symbol_frame_map_content_digest({"000001.SH": frame}, stage="replay_bound_market_env")}}
        for lane in ("challenger", "incumbent")
    }


def _continuous_account_evidence() -> dict[str, object]:
    return {
        "status": "ok",
        "semantics_version": "account_epoch_events_continuous_t1_v1",
        "effective_execution_day_count": 25,
        "continuity_contract_digest": "continuous-account-contract",
        "facts_only": True,
    }


def _patch_formal_reference_preroll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_replay_trading_days",
        lambda *, evaluation_trading_days: [
            (
                date.fromisoformat(str(evaluation_trading_days[0]))
                - timedelta(days=1)
            ).isoformat(),
            *[str(item) for item in evaluation_trading_days],
        ],
    )


def test_rolling_account_evidence_requires_25_original_execution_days(
    tmp_path: Path,
) -> None:
    replay_days = _fair_replay_days("2026-06-22")
    evaluation_days = replay_days[-25:]
    account_root = tmp_path / "research_accounting"
    history_root = account_root / "account_snapshot_history"
    history_root.mkdir(parents=True)
    epoch_id = "research_formal_current_20260518"
    (account_root / "account_epoch.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "epoch_id": epoch_id,
                "reset_at": f"{replay_days[0]}T00:00:00+08:00",
                "initial_capital": 200000.0,
                "source": ROLLING_RESEARCH_SEED_SOURCE,
                "research_only": True,
            }
        ),
        encoding="utf-8",
    )
    (account_root / "account_events.jsonl").write_text("", encoding="utf-8")
    for trading_day in replay_days:
        (history_root / f"{trading_day}_account_snapshot.json").write_text(
            json.dumps(
                {
                    "status": "ok",
                    "as_of_date": trading_day,
                    "epoch_id": epoch_id,
                }
            ),
            encoding="utf-8",
        )
    execution_days = [
        {
            "execution_date": trading_day,
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
            "execution_input_identity": {"buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION},
        }
        for trading_day in evaluation_days
    ]
    report = {
        "results": {
            "backfill": {
                "rolling_research_account": {
                    "status": "ok",
                    "account_snapshot_root": str(account_root),
                    "execution_day_count": 25,
                    "execution_days": execution_days,
                }
            }
        }
    }

    valid = eval_flow_helpers._build_rolling_research_account_evidence(
        replay_report=report,
        replay_trading_days=replay_days,
        evaluation_trading_days=evaluation_days,
    )
    assert valid["status"] == "ok"
    assert valid["observed_execution_day_count"] == 25

    for version in (None, "legacy", {"invalid": "shape"}):
        execution_days[0]["execution_input_identity"] = {"buy_quantity_contract_version": version}
        invalid_quantity = eval_flow_helpers._build_rolling_research_account_evidence(
            replay_report=report, replay_trading_days=replay_days,
            evaluation_trading_days=evaluation_days,
        )
        assert invalid_quantity["status"] == "error"
        assert invalid_quantity["effective_execution_day_count"] == 0
    execution_days[0]["execution_input_identity"] = {"buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION}

    report["results"]["backfill"]["rolling_research_account"][
        "execution_day_count"
    ] = 0
    stale_resume = eval_flow_helpers._build_rolling_research_account_evidence(
        replay_report=report,
        replay_trading_days=replay_days,
        evaluation_trading_days=evaluation_days,
    )
    assert stale_resume["status"] == "error"
    assert stale_resume["effective_execution_day_count"] == 0


def test_sidecar_replay_bootstraps_calendar_facade_only_when_unconfigured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    bootstrap_calls: list[str] = []
    calendar_calls = 0

    def _get_calendar_service() -> object:
        nonlocal calendar_calls
        calendar_calls += 1
        if calendar_calls == 1:
            raise RuntimeError("TradingCalendarService 尚未由组合根配置")
        return object()

    monkeypatch.setattr(calendar_service, "get_calendar_service", _get_calendar_service)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: bootstrap_calls.append("bootstrapped"),
    )

    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert bootstrap_calls == ["bootstrapped"]

    monkeypatch.setattr(calendar_service, "get_calendar_service", lambda: object())
    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert bootstrap_calls == ["bootstrapped"]


def test_sidecar_replay_does_not_swallow_unrelated_calendar_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    monkeypatch.setattr(
        calendar_service,
        "get_calendar_service",
        lambda: (_ for _ in ()).throw(RuntimeError("calendar_provider_broken")),
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: pytest.fail("unexpected bootstrap"),
    )

    with pytest.raises(RuntimeError, match="calendar_provider_broken"):
        eval_flow_helpers._ensure_replay_services_configured_for_sidecar()


def test_sidecar_replay_reconfigures_composition_root_after_bootstrap_short_circuit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.trading import calendar_service

    calendar_calls = 0
    composition_root_calls: list[str] = []

    def _get_calendar_service() -> object:
        nonlocal calendar_calls
        calendar_calls += 1
        if calendar_calls < 3:
            raise RuntimeError("TradingCalendarService 尚未由组合根配置")
        return object()

    monkeypatch.setattr(calendar_service, "get_calendar_service", _get_calendar_service)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_bootstrap_replay_services_for_sidecar",
        lambda: None,
    )
    monkeypatch.setattr(
        "bootstrap_app_services.register_di_lifecycle_services",
        lambda _container: composition_root_calls.append("registered"),
    )

    eval_flow_helpers._ensure_replay_services_configured_for_sidecar()
    assert composition_root_calls == ["registered"]


@pytest.mark.parametrize("request_replaced", [False, True])
def test_execute_policy_raw_compare_sidecar_uses_raw_return_and_policy_named_result(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    request_replaced: bool,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps(
            {
                "evaluation_target_source": "policy_raw_seat_local",
                "promotion_minimum_profitability_delta": 0.02,
                "shared_execution_condition_identity": {"content_digest": "unvalidated_request_value"},
                "evaluation_snapshot_input_receipt": {"content_digest": "unvalidated_request_value"},
            }
        ),
        encoding="utf-8",
    )
    result_path = tmp_path / "policy_raw_compare_result.json"
    if request_replaced:
        result_path.write_text("prior-result", encoding="utf-8")

    def execute(**_kwargs: object) -> dict[str, object]:
        if request_replaced:
            replaced = json.loads(request_path.read_text(encoding="utf-8"))
            replaced["promotion_minimum_profitability_delta"] = 0.10
            request_path.write_text(json.dumps(replaced), encoding="utf-8")
        return {
            "status": "executed",
            "reason": "formal_reference_replay_completed",
            "compare_window_start": "2026-07-01",
            "compare_window_end": "2026-07-31",
            "paired_input_digest_validation": {
                "status": "ok",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-31"),
            },
            "paired_rolling_account_validation": _continuous_account_evidence(),
            "compare_summary": {
                "status": "degraded",
                "effective_25d_evidence_status": "ok",
                "promotion_metric_scope": "post_training_oos",
                "evaluation_target_source": "policy_raw_seat_local",
                "execution_semantics_ok": True,
                "profitability_after_fee": 0.04,
                "formal_reference_eval": {"status": "executed"},
            },
            "incumbent_formal_reference_eval": {
                "status": "executed",
                "evaluation_target_source": "policy_raw_seat_local",
            },
            "incumbent_compare_candidate": {
                "artifact_id": "incumbent-artifact",
                "summary": {
                    "status": "degraded",
                    "effective_25d_evidence_status": "ok",
                    "promotion_metric_scope": "post_training_oos",
                    "evaluation_target_source": "policy_raw_seat_local",
                    "execution_semantics_ok": True,
                    "profitability_after_fee": 0.01,
                    "formal_reference_eval": {"status": "executed"},
                },
            },
        }

    monkeypatch.setattr(eval_flow_helpers, "_execute_formal_reference_eval_sidecar_impl", execute)
    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger-artifact",
    )

    if request_replaced:
        assert out["status"] == "error"
        assert out["reason"] == "policy_raw_compare_request_changed"
        assert result_path.read_text(encoding="utf-8") == "prior-result"
        return

    assert out["status"] == "ready"
    assert out["winner"] == "challenger"
    assert out["rl_serving_date_semantics"] == RL_SERVING_DATE_SEMANTICS
    assert out["shared_execution_condition_identity"] == _paired_execution_evidence()["shared_execution_condition_identity"]
    assert out["evaluation_snapshot_input_receipt"] == _snapshot_input_receipt("2026-07-31")
    assert out["promotion_minimum_profitability_delta"] == pytest.approx(0.02)
    assert (
        out["account_seed_contract_version"]
        == POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    )
    assert out["deltas"]["profitability_after_fee"] == pytest.approx(0.03)
    assert out["evidence_source"] == "research_paired_policy_raw_post_training_oos"
    assert "incumbent_formal_reference_eval" not in out
    persisted = json.loads(result_path.read_text(encoding="utf-8"))
    assert persisted["record_type"] == "research_only_policy_raw_compare_result"
    assert persisted["rl_serving_date_semantics"] == RL_SERVING_DATE_SEMANTICS
    assert persisted["shared_execution_condition_identity"] == out["shared_execution_condition_identity"]
    assert persisted["evaluation_snapshot_input_receipt"] == out["evaluation_snapshot_input_receipt"]
    assert persisted["report_identity"]["revision"] == "policy_raw_compare_report_v2"
    assert persisted["report_identity"]["lane"] == "policy_raw"
    assert "run_id" in persisted["report_identity"]
    assert len(persisted["report_identity"]["report_content_digest"]) == 64
    assert persisted["report_content_digest"] == persisted["report_identity"]["report_content_digest"]
    assert out["report_identity"] == persisted["report_identity"]
    assert eval_flow_helpers._validate_policy_raw_compare_report_identity(persisted)["status"] == "ok"
    tampered = dict(persisted)
    tampered["winner"] = "incumbent"
    assert eval_flow_helpers._validate_policy_raw_compare_report_identity(tampered)["status"] == "invalid"
    assert not (tmp_path / "formal_reference_eval_result.json").exists()



@pytest.mark.parametrize("replace_report", [False, True])
def test_finalize_uses_only_the_report_produced_by_this_comparison(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, replace_report: bool,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps({"evaluation_target_source": "policy_raw_seat_local"}), encoding="utf-8")
    before = request_path.read_bytes()
    expected_report = {
        "status": "ready",
        "winner": "challenger",
        "challenger_artifact_id": "challenger",
        "incumbent_compare_candidate": {"artifact_id": "paired-incumbent"},
        "compare_summary": {"profitability_after_fee": 0.04},
    }

    def compare(**_kwargs: object) -> dict[str, object]:
        outcome = eval_flow_helpers._persist_policy_raw_compare_result(
            request_path=request_path, outcome=expected_report,
        )
        if replace_report:
            replacement = eval_flow_helpers._persist_policy_raw_compare_result(
                request_path=request_path, outcome={**expected_report, "winner": "incumbent"},
            )
            assert replacement["report_content_digest"] != outcome["report_content_digest"]
            report = json.loads((tmp_path / "policy_raw_compare_result.json").read_text(encoding="utf-8"))
            assert eval_flow_helpers._validate_policy_raw_compare_report_identity(report)["status"] == "ok"
        return outcome

    monkeypatch.setattr(eval_flow_helpers, "_execute_policy_raw_compare_sidecar", compare)
    finalized = eval_flow_helpers.finalize_policy_raw_compare_after_artifact_ready(
        runtime_context={
            "meta": {}, "run_dir": tmp_path, "artifact_id": "challenger",
            "tt": "trend", "as_of_date": "2026-07-31", "seed": 123,
            "challenger_compare_summary": {"policy_raw_compare": {"request_path": str(request_path)}},
            "optimization_context": {}, "quality_gate_payload": {}, "evidence_gate": {},
            "compare_incumbent_candidate": {"artifact_id": "previous-incumbent"},
            "promotion_decision": {}, "bootstrap_incumbent_decision": {},
            "final_artifact_metadata": {}, "compare_cfg": {}, "window": 25,
            "curriculum_plan": {}, "incumbent_candidate": None,
            "_evaluate_bootstrap_incumbent_decision": lambda **_kwargs: {},
        },
    )
    policy_raw = finalized["final_artifact_metadata"]["policy_raw_compare"]
    incumbent = finalized["compare_incumbent_candidate"]
    assert isinstance(policy_raw, dict) and isinstance(incumbent, dict)
    if replace_report:
        assert policy_raw["status"] == "error"
        assert policy_raw["reason"] == "policy_raw_report_result_changed"
        assert incumbent["artifact_id"] == "previous-incumbent"
        assert finalized["promotion_decision"]["promoted"] is False
        assert "compare_baseline_source" not in finalized["optimization_context"]
    else:
        assert policy_raw["status"] == "ready"
        assert incumbent["artifact_id"] == "paired-incumbent"
        assert finalized["optimization_context"]["compare_baseline_source"] == "paired_policy_raw"
    assert request_path.read_bytes() == before


def test_policy_raw_compare_binds_outer_window_for_recent_fair25d_overlap(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps({"evaluation_target_source": "policy_raw_seat_local"}),
        encoding="utf-8",
    )
    start, end, cutoff = "2026-09-22", "2026-11-03", "2026-11-03"
    paired = _paired_execution_evidence()
    receipt = _snapshot_input_receipt(end)
    challenger_fairness = {
        "status": "research_current_overlap",
        "can_be_used_for_replace_decision": False,
        "required_for_replace_decision": True,
        "expected_trading_days": 26,
        "complete_trading_days": 26,
        "missing_days_union_count": 0,
        "temporal_oos_qualification": {
            "status": "research_current_overlap",
            "challenger_training_as_of_date": cutoff,
            "compare_window_start": start,
            "compare_window_end": end,
        },
    }
    incumbent_fairness = {
        "can_be_used_for_replace_decision": True,
        "temporal_oos_qualification": {
            "status": "ok",
            "challenger_training_as_of_date": cutoff,
            "compare_window_start": start,
            "compare_window_end": end,
        },
    }

    def summary(*, profitability: float, fairness: dict[str, object]) -> dict[str, object]:
        return {
            "status": "ready",
            "effective_25d_evidence_status": "ok",
            "promotion_metric_scope": "recent_fair25d",
            "promotion_metric_scope_facts": _recent_fair25d_facts(cutoff, start, end),
            "evaluation_target_source": "policy_raw_seat_local",
            "execution_semantics_ok": True,
            "profitability_after_fee": profitability,
            "formal_reference_eval": {
                "status": "executed",
                "replay_window_coverage_facts": fairness,
                "shared_execution_condition_identity": paired["shared_execution_condition_identity"],
                "evaluation_snapshot_input_receipt": receipt,
            },
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "executed",
            "compare_window_start": start,
            "compare_window_end": end,
            "paired_input_digest_validation": {
                "status": "ok",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "shared_execution_condition_identity": paired["shared_execution_condition_identity"],
                "evaluation_snapshot_input_receipt": receipt,
            },
            "paired_rolling_account_validation": _continuous_account_evidence(),
            "compare_summary": summary(profitability=0.04, fairness=challenger_fairness),
            "incumbent_formal_reference_eval": {
                "status": "executed",
                "evaluation_target_source": "policy_raw_seat_local",
            },
            "incumbent_compare_candidate": {
                "artifact_id": "incumbent-artifact",
                "summary": summary(profitability=0.01, fairness=incumbent_fairness),
            },
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="stable",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "ready"
    assert out["promotion_metric_scope"] == "recent_fair25d"
    assert out["policy_raw_fairness_qualification"]["can_be_used_for_model_promotion"] is True, out["policy_raw_fairness_qualification"]

    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_qualification_facts

    read = resolve_policy_raw_qualification_facts(out)
    assert read["can_be_used_for_model_promotion"] is True
    assert read["temporal_oos_status"] == "research_current_overlap"

    canonical = _require_mapping(out["policy_raw_fairness_qualification"])
    bound_challenger = _require_mapping(canonical["challenger_fairness_window_qualification"])
    bound_incumbent = _require_mapping(canonical["incumbent_fairness_window_qualification"])
    for invalid_values in (
        {"complete_trading_days": 25, "missing_days_union_count": 1},
        {"complete_trading_days": 26.0},
        {"can_be_used_for_replace_decision": "false"},
        {"legacy_read_only": True},
        {"selector_temporal_identity": {"historical_override_only": True}},
        {"temporal_oos_qualification": {"status": "unavailable"}},
    ):
        invalid_challenger = {**bound_challenger, **invalid_values}
        blocked = build_policy_raw_qualification_facts(
            challenger_fairness=invalid_challenger,
            incumbent_fairness=bound_incumbent,
            promotion_metric_scope="recent_fair25d",
            recent_fair25d_status="ok",
            recent_fair25d_reason="",
        )
        assert blocked["can_be_used_for_model_promotion"] is False
        bad_record = {**canonical, "challenger_fairness_window_qualification": invalid_challenger}
        assert resolve_policy_raw_qualification_facts(
            {**out, "policy_raw_fairness_qualification": bad_record}
        )["can_be_used_for_model_promotion"] is False


def test_policy_raw_sidecar_rechecks_candidate_manifest_lifecycle_identity(tmp_path: Path) -> None:
    run_dir = tmp_path / "training_runs" / "candidate"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text(json.dumps({"status": "running"}), encoding="utf-8")
    registry_path = tmp_path / "trader_rl_serving_registry_override.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "candidate-artifact",
                        "manifest_path": str(manifest_path),
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    request = {"trader_rl_serving_registry_override_path": str(registry_path)}

    blocked = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "policy_raw_candidate_manifest_not_completed:trend:running"

    manifest_path.write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    missing_identity = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert missing_identity["status"] == "blocked"
    assert missing_identity["reason"] == "policy_raw_candidate_manifest_artifact_identity_missing"

    manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "candidate-artifact"}},
            }
        ),
        encoding="utf-8",
    )
    ready = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="trend",
        artifact_id="candidate-artifact",
    )
    assert ready["status"] == "ready"
    assert ready["reason"] == "candidate_manifest_completed_and_identity_matched"


def test_paired_request_cannot_freeze_or_replay_a_misbound_incumbent_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({"status": "completed", "stages": {"artifact": {"artifact_id": "another-run"}}}),
        encoding="utf-8",
    )
    registry = tmp_path / "incumbent_registry.json"
    registry.write_text(
        json.dumps({"incumbents": {"trend": {"artifact_id": "incumbent", "manifest_path": str(manifest)}}}),
        encoding="utf-8",
    )
    sidecar_dir = tmp_path / "new_request"
    result = eval_flow_helpers._build_formal_reference_eval_sidecar_contract(
        run_dir=tmp_path / "training_runs" / "candidate",
        run_id="candidate", trader_type="trend", as_of_date="2026-11-17", artifact_id="another-run",
        challenger_compare_summary={}, challenger_compare_score=0.0, promotion_decision={},
        compatibility_signature={}, frozen_incumbent_registry_path=str(registry),
        sidecar_dir_override=sidecar_dir, fair25d_trading_days=[],
    )
    expected = "policy_raw_incumbent_manifest_artifact_identity_mismatch"
    assert result["reason"] == expected
    assert result["request_path"] == ""
    assert not sidecar_dir.exists()

    candidate_registry = tmp_path / "candidate_registry.json"
    candidate_registry.write_text(
        json.dumps({"incumbents": {"trend": {"artifact_id": "another-run", "manifest_path": str(manifest)}}}),
        encoding="utf-8",
    )
    request = tmp_path / "policy_raw_compare_request.json"
    request.write_text(json.dumps({
        "evaluation_target_source": "policy_raw_seat_local",
        "trader_types": ["trend"],
        "trader_rl_serving_registry_override_path": str(candidate_registry),
        "incumbent_trader_rl_serving_registry_override_path": str(registry),
    }), encoding="utf-8")
    execute = eval_flow_helpers._execute_formal_reference_eval_sidecar_impl
    result = execute(runtime_dir=tmp_path, request_path=request, trader_type="trend", artifact_id="another-run")
    assert result["reason"] == expected


def test_policy_raw_sidecar_accepts_only_verified_migration_identity(tmp_path: Path) -> None:
    run_dir = tmp_path / "training_runs" / "stable_migration"
    run_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    source_artifact_id = "trader_rl_stable_source"
    published_artifact_id = "trader_rl_stable_source__v11dm_fullslot_v1"
    target_signature = {
        "trader_type": "stable",
        "observation_schema_version": "d1_observation_v11_global_market_env_candidate",
        "observation_feature_count": 485,
    }
    registry_path = tmp_path / "trader_rl_serving_registry_override.json"
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": published_artifact_id,
                        "manifest_path": str(manifest_path),
                        "signature": target_signature,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    manifest = {
        "status": "completed",
        "stages": {"artifact": {"artifact_id": source_artifact_id}},
        "metadata": {
            "model_compatibility_signature": target_signature,
            "deterministic_observation_migration": {
                "status": "applied",
                "migration_id": "v10_3_to_v11_full_slot_first_layer_fold_v1",
                "source_artifact_id": source_artifact_id,
                "retired_source_audit_artifact_id": source_artifact_id,
                "target_signature": target_signature,
                "requires_full_active_slots": True,
                "automatic_fallback_allowed": False,
                "equivalence": {"status": "equivalent"},
                "reload_equivalence": {"status": "equivalent"},
            },
        },
    }
    migration = manifest["metadata"]["deterministic_observation_migration"]
    migration["applied_at_utc"] = "2026-07-30T06:55:19Z"
    registry_payload = json.loads(registry_path.read_text(encoding="utf-8"))
    registry_entry = registry_payload["incumbents"]["stable"]
    registry_entry["summary"] = {"artifact_id": published_artifact_id}
    registry_entry["updated_at_utc"] = migration["applied_at_utc"]
    registry_entry["deterministic_observation_migration"] = dict(migration)
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    request = {"trader_rl_serving_registry_override_path": str(registry_path)}

    ready = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert ready["status"] == "ready"
    assert ready["reason"] == "candidate_manifest_completed_and_migration_identity_matched"

    registry_payload["incumbents"]["stable"]["summary"]["artifact_id"] = "different-published-artifact"
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    mismatched_target = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert mismatched_target["status"] == "blocked"
    assert mismatched_target["reason"] == "policy_raw_candidate_manifest_artifact_identity_mismatch"

    registry_payload["incumbents"]["stable"]["summary"]["artifact_id"] = published_artifact_id
    registry_path.write_text(json.dumps(registry_payload), encoding="utf-8")
    manifest["metadata"]["deterministic_observation_migration"]["automatic_fallback_allowed"] = True
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    blocked = _validate_policy_raw_candidate_manifest_ready(
        request_payload=request,
        trader_type="stable",
        artifact_id=published_artifact_id,
    )
    assert blocked["status"] == "blocked"
    assert blocked["reason"] == "policy_raw_candidate_manifest_artifact_identity_mismatch"


def test_policy_raw_compare_preserves_underlying_replay_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps({"evaluation_target_source": "policy_raw_seat_local"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "error",
            "reason": "policy_raw_rolling_account_evidence_incomplete",
            "paired_rolling_account_validation": {"status": "error"},
            "facts_only": True,
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="opportunistic",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "error"
    assert out["reason"] == "policy_raw_rolling_account_evidence_incomplete"
    assert out["paired_rolling_account_validation"] == {"status": "error"}


@pytest.mark.parametrize(
    ("challenger_source", "incumbent_source", "challenger_execution_ok", "incumbent_execution_ok", "reason"),
    [
        (
            "policy_raw_seat_local",
            "formal_current",
            True,
            False,
            "policy_raw_compare_target_source_mismatch",
        ),
        (
            "policy_raw_seat_local",
            "policy_raw_seat_local",
            True,
            False,
            "policy_raw_compare_execution_semantics_mismatch",
        ),
    ],
)
def test_policy_raw_compare_fails_closed_on_asymmetric_semantics(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    challenger_source: str,
    incumbent_source: str,
    challenger_execution_ok: bool,
    incumbent_execution_ok: bool,
    reason: str,
) -> None:
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(
        json.dumps({"evaluation_target_source": "policy_raw_seat_local"}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_execute_formal_reference_eval_sidecar_impl",
        lambda **_kwargs: {
            "status": "executed",
            "paired_input_digest_validation": {
                "status": "ok",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            },
            "compare_summary": {
                "effective_25d_evidence_status": "ok",
                "evaluation_target_source": challenger_source,
                "execution_semantics_ok": challenger_execution_ok,
                "profitability_after_fee": 0.04,
                "formal_reference_eval": {"status": "executed"},
            },
            "incumbent_formal_reference_eval": {"status": "executed"},
            "incumbent_compare_candidate": {
                "artifact_id": "incumbent-artifact",
                "summary": {
                    "effective_25d_evidence_status": "ok",
                    "evaluation_target_source": incumbent_source,
                    "execution_semantics_ok": incumbent_execution_ok,
                    "profitability_after_fee": 0.01,
                    "formal_reference_eval": {"status": "executed"},
                },
            },
        },
    )

    out = _execute_policy_raw_compare_sidecar(
        runtime_dir=tmp_path,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger-artifact",
    )

    assert out["status"] == "error"
    assert out["reason"] == reason
    assert "winner" not in out


@pytest.mark.parametrize(
    ("tamper", "reason"),
    [
        ("none", "policy_raw_challenger_wins"),
        ("local_path", "policy_raw_challenger_wins"),
        ("repeat_group_id", "policy_raw_cross_seed_repeat_group_id_mismatch"),
        ("fine_symbols_hash", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("observation_schema_version", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("active_symbol_permutation_policy", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("missing_prior_identity", "policy_raw_cross_seed_selection_identity_missing"),
        ("data_value_changed", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("data_missing_both", "training_tradability_identity_missing_or_invalid"),
        ("data_old_version", "formal_repeat_prepared_data_identity_missing_or_invalid:prior"),
        ("data_stage_missing", "formal_repeat_prepared_data_identity_missing_or_invalid:prior:stage2_fine"),
        ("data_digest_invalid", "formal_repeat_prepared_data_identity_missing_or_invalid:prior:stage2_fine"),
        ("snapshot_missing", "policy_raw_snapshot_input_receipt_invalid"),
        ("snapshot_bad_hash", "policy_raw_snapshot_input_receipt_invalid"),
        ("snapshot_changed", "policy_raw_cross_seed_snapshot_input_receipt_mismatch"),
        ("market_changed", "policy_raw_cross_seed_bound_market_env_identity_mismatch"),
        ("market_missing", "policy_raw_bound_market_env_identity_invalid"),
        ("market_prior_missing", "policy_raw_cross_seed_bound_market_env_identity_mismatch"),
        ("market_invalid", "policy_raw_bound_market_env_identity_invalid"),
        ("sector_changed", "policy_raw_cross_seed_sector_calibration_identity_mismatch"),
        ("sector_missing", "policy_raw_sector_calibration_identity_invalid"),
        ("sector_prior_missing", "policy_raw_cross_seed_sector_calibration_identity_mismatch"),
        ("risk_changed", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("risk_both_missing", "formal_repeat_training_risk_snapshot_invalid:prior"),
        ("risk_both_bad_hash", "formal_repeat_training_risk_snapshot_invalid:prior"),
        ("risk_diagnostic_path", "policy_raw_challenger_wins"),
        ("policy_changed", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("policy_both_missing", "formal_repeat_training_policy_snapshot_invalid:prior"),
        ("policy_both_bad_hash", "formal_repeat_training_policy_snapshot_invalid:prior"),
        ("policy_diagnostic_path", "policy_raw_challenger_wins"),
        ("execution_missing", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("execution_prior_missing", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("execution_both_missing", "training_tradability_identity_missing_or_invalid"),
        ("execution_bad_hash", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("execution_prior_bad_hash", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("execution_both_bad_hash", "training_tradability_identity_missing_or_invalid"),
        ("execution_changed", "policy_raw_cross_seed_selection_identity_mismatch"),
        ("commission_changed", "policy_raw_cross_seed_execution_condition_identity_mismatch"),
        ("slippage_changed", "policy_raw_cross_seed_execution_condition_identity_mismatch"),
    ],
)
def test_actual_repeat_lineage_producer_feeds_policy_raw_consumer(tamper: str, reason: str) -> None:
    from zservices.training.rl_training_runtime_eval_flow_helpers import _build_relative_cross_seed_context
    from zservices.training.rl_training_runtime_schedule import build_relative_cross_seed_prior

    compare = {
        "status": "ready", "winner": "challenger", "incumbent_artifact_id": "incumbent",
        "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
        "compare_window_start": "2026-07-17", "compare_window_end": "2026-08-20",
        "compare_summary": _policy_raw_temporal_summary(
            "2026-07-16", "2026-07-17", "2026-08-20", promotion_metric_scope="recent_fair25d"
        ),
        "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-08-20"),
        "selector_snapshot_content_digest": "selector", "account_seed_content_digest": "account",
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": _recent_fair25d_facts(
            "2026-07-16", "2026-07-17", "2026-08-20"
        ),
        "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
        "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
        "rolling_research_account_evidence": _continuous_account_evidence(),
    }
    _attach_canonical_policy_raw_qualification(compare)
    metadata: dict[str, object] = {
        "trader_type": "trend", "schedule_mode": "formal", "as_of_date": "2026-07-16",
        "seed": 101, "repeat_group_id": "batch:trend:formal", "repeat_index": 1, "repeat_total": 2,
        "candidate_snapshot_path": "candidate.json", "candidate_snapshot_as_of_date": "2026-07-16",
        "candidate_snapshot_kind": "formal_selector_snapshot_selected_symbols_v1",
        "broad_symbols_hash": "broad-v1", "fine_symbols_hash": "fine-v1",
        "broad_symbol_count": 8, "fine_symbol_count": 8,
        "fine_selection_policy": {"mode": "candidate_order_prefix_then_seeded_backfill"},
        "active_symbol_permutation_policy": "episode_static_v1",
        "observation_schema_version": "obs-v1",
        "observation_contract": {"feature_set_id": "features-v1"},
        "formal_repeat_confirmation_required": True, "formal_repeat_promotion_final": True,
        "prepared_training_data_identity": _prepared_training_identity(),
        "training_policy_config_snapshot": _training_policy_snapshot(),
        "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
        "compare_summary": {
            "evaluation_target_source": "policy_raw_seat_local",
            "policy_raw_execution_evidence": {
                "fairness_window_qualification": _apply_temporal_oos_qualification(
                    fairness_window_qualification={"can_be_used_for_replace_decision": True},
                    challenger_training_as_of_date="2026-07-16",
                    compare_window_start="2026-06-15", compare_window_end="2026-07-16",
                ),
            },
        },
    }
    prior = build_relative_cross_seed_prior(
        result={
            "run_id": "seed1", "artifact_id": "candidate1", "trader_type": "trend",
            "manifest_path": "synthetic_manifest_not_read.json",
            "promotion_decision": {"incumbent_artifact_id": "incumbent", "policy_raw_compare": compare},
        },
        manifest={"metadata": metadata},
    )
    current_metadata = {**metadata, "seed": 102, "repeat_index": 2, "relative_cross_seed_prior": prior}
    if tamper.startswith("execution_"):
        current_identity = _prepared_training_identity(suspended=tamper == "execution_changed")
        if tamper.endswith("missing"):
            current_identity.pop("execution_facts")
        elif tamper.endswith("bad_hash"):
            execution_facts = current_identity["execution_facts"]
            assert isinstance(execution_facts, dict)
            execution_facts["sha256"] = "g" * 64
        if not tamper.startswith("execution_prior_"):
            current_metadata["prepared_training_data_identity"] = current_identity
        if tamper.startswith(("execution_both_", "execution_prior_")):
            prior["identity"]["selection_identity"]["prepared_training_data_identity"] = json.loads(json.dumps(current_identity))
    elif tamper.startswith("policy_"):
        current_snapshot = json.loads(json.dumps(metadata["training_policy_config_snapshot"]))
        if tamper == "policy_changed":
            current_snapshot["config"]["stop_loss_policy"]["enabled"] = False
            current_snapshot["config_sha256"] = _execution_condition_digest(current_snapshot["config"])
        elif tamper == "policy_both_missing":
            current_snapshot = {}
        elif tamper == "policy_both_bad_hash":
            current_snapshot["config_sha256"] = "0" * 64
        else:
            current_snapshot["source"] = "different/seed2/policy.json"
        current_metadata["training_policy_config_snapshot"] = current_snapshot
        if tamper in {"policy_both_missing", "policy_both_bad_hash"}:
            prior["identity"]["selection_identity"]["training_policy_config_snapshot"] = current_snapshot
    elif tamper.startswith("risk_"):
        current_snapshot = json.loads(json.dumps(metadata["training_risk_config_snapshot"]))
        if tamper == "risk_changed":
            current_snapshot["config"]["max_position_size"] = 0.2
            current_snapshot["config_sha256"] = _execution_condition_digest(current_snapshot["config"])
        elif tamper == "risk_both_missing":
            current_snapshot = {}
        elif tamper == "risk_both_bad_hash":
            current_snapshot["config_sha256"] = "0" * 64
        else:
            current_snapshot["paper_active_override"] = {"path": "different/seed2/path"}
        current_metadata["training_risk_config_snapshot"] = current_snapshot
        if tamper in {"risk_both_missing", "risk_both_bad_hash"}:
            prior["identity"]["selection_identity"]["training_risk_config_snapshot"] = current_snapshot
    elif tamper == "local_path":
        current_metadata["candidate_snapshot_path"] = "repeat2/candidate.json"
    elif tamper.startswith("data_"):
        identity = prior["identity"]
        assert isinstance(identity, dict)
        selection_identity = identity["selection_identity"]
        assert isinstance(selection_identity, dict)
        if tamper == "data_missing_both":
            selection_identity["prepared_training_data_identity"] = {}
            current_metadata["prepared_training_data_identity"] = {}
        elif tamper in {"data_old_version", "data_stage_missing", "data_digest_invalid"}:
            invalid = _prepared_training_identity()
            if tamper == "data_old_version":
                invalid["contract_version"] = "old"
            elif tamper == "data_stage_missing":
                invalid.pop("stage2_fine")
            else:
                stage = invalid["stage2_fine"]
                assert isinstance(stage, dict)
                stage["sha256"] = "invalid"
            selection_identity["prepared_training_data_identity"] = invalid
            current_metadata["prepared_training_data_identity"] = invalid
        else:
            changed_identity = _prepared_training_identity()
            stage = changed_identity["stage2_fine"]
            assert isinstance(stage, dict)
            stage["sha256"] = "a" * 64
            current_metadata["prepared_training_data_identity"] = changed_identity
    elif tamper == "missing_prior_identity":
        identity = prior["identity"]
        assert isinstance(identity, dict)
        identity.pop("selection_identity")
    elif tamper.startswith("sector_"):
        if tamper == "sector_prior_missing":
            prior["policy_raw_compare"].pop("sector_calibration")
        elif tamper == "sector_missing":
            compare.pop("sector_calibration")
        else:
            binding = _paired_sector_calibration_identity()
            lane = _require_mapping(binding["incumbent"])
            node = _require_mapping(lane["trend"])
            node["heat_strength_high"] = 0.8
            binding["incumbent"] = {"trend": node}
            compare["sector_calibration"] = binding
    elif tamper.startswith("market_"):
        compare = dict(compare)
        if tamper == "market_prior_missing":
            prior["policy_raw_compare"].pop("bound_market_env")
        elif tamper == "market_missing":
            compare.pop("bound_market_env")
        else:
            binding = _paired_bound_market_env_identity(probability=0.8)
            if tamper == "market_invalid":
                binding["challenger"]["trend"]["frame"]["sha256"] = "not-a-digest"
            compare["bound_market_env"] = binding
    elif tamper.startswith("snapshot_"):
        compare = dict(compare)
        if tamper == "snapshot_missing":
            compare.pop("evaluation_snapshot_input_receipt")
        else:
            receipt = _snapshot_input_receipt("2026-08-20", generation="changed")
            if tamper == "snapshot_bad_hash":
                receipt["content_digest"] = "0" * 64
            compare["evaluation_snapshot_input_receipt"] = receipt
    elif tamper == "repeat_group_id":
        current_metadata["repeat_group_id"] = "separate-batch:trend:formal"
    elif tamper in {"commission_changed", "slippage_changed"}:
        changed_field = tamper.removesuffix("_changed")
        shared = _require_mapping(compare["shared_execution_condition_identity"])
        changed = {**shared, changed_field: 0.002}
        changed["content_digest"] = _execution_condition_digest({
            key: value for key, value in changed.items()
            if key not in {"status", "reasons", "content_digest", "facts_only"}
        })
        compare = {**compare, "shared_execution_condition_identity": changed}
    elif tamper != "none":
        current_metadata[tamper] = "changed"
    context = _build_relative_cross_seed_context(
        meta=current_metadata, trader_type="trend", as_of_date="2026-07-16", seed=102,
        incumbent_candidate={"artifact_id": "incumbent"},
    )
    outcome = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate2", policy_raw_compare=compare, relative_cross_seed_context=context,
    )
    assert outcome["reason"] == reason
    assert outcome["promoted"] is (tamper in {"none", "local_path", "risk_diagnostic_path", "policy_diagnostic_path"})
    if tamper in {"none", "repeat_group_id", "commission_changed", "slippage_changed"}:
        raw_summary = compare["compare_summary"]
        assert isinstance(raw_summary, dict)
        registry_gate = _evaluate_registry_write_gate(
            promotion_decision=outcome,
            challenger_summary={
                **raw_summary, "status": "ready", "promotion_metric_scope": "recent_fair25d",
                "policy_raw_compare": compare,
            },
            runtime_metadata={**current_metadata, "training_release_lane": "formal_challenger"},
        )
        assert registry_gate["allowed"] is (tamper == "none"), registry_gate
        if tamper == "repeat_group_id":
            assert registry_gate["reason"] == "promotion_decision_not_promoted"
        elif tamper in {"commission_changed", "slippage_changed"}:
            assert registry_gate["reason"] == "formal_challenger_execution_condition_identity_mismatch"
    if tamper.startswith("execution_"):
        expected = ("formal_repeat_training_execution_facts_mismatch" if tamper == "execution_changed"
                    else "training_tradability_identity_missing_or_invalid")
        assert expected in outcome["decision_reasons"]
    if tamper == "data_missing_both":
        assert "formal_repeat_prepared_data_identity_missing_or_invalid:prior" in outcome["decision_reasons"]


@pytest.mark.parametrize("current_semantics, prior_semantics", [
    (RL_SERVING_DATE_SEMANTICS, RL_SERVING_DATE_SEMANTICS),
    (None, RL_SERVING_DATE_SEMANTICS),
    ("first_window_v0", RL_SERVING_DATE_SEMANTICS),
    (RL_SERVING_DATE_SEMANTICS, None),
    (RL_SERVING_DATE_SEMANTICS, "first_window_v0"),
    ("first_window_v0", "first_window_v0"),
    ("as_of_aligned_latest_window_v1", RL_SERVING_DATE_SEMANTICS),
    (RL_SERVING_DATE_SEMANTICS, "as_of_aligned_latest_window_v1"),
    ("as_of_aligned_latest_window_v1", "as_of_aligned_latest_window_v1"),
    (None, None),
])
def test_policy_raw_promotion_requires_matching_independent_second_seed(current_semantics, prior_semantics) -> None:
    compare = {
        "status": "ready",
        "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
        "winner": "challenger",
        "incumbent_artifact_id": "incumbent-artifact",
        "compare_window_start": "2026-07-17",
        "compare_window_end": "2026-08-20",
        "compare_summary": _policy_raw_temporal_summary(
            "2026-07-16", "2026-07-17", "2026-08-20", promotion_metric_scope="recent_fair25d"
        ),
        "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-08-20"),
        "selector_snapshot_content_digest": "selector-digest",
        "account_seed_content_digest": "account-digest",
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": _recent_fair25d_facts(
            "2026-07-16", "2026-07-17", "2026-08-20"
        ),
        "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
        "policy_raw_execution_evidence": {
            "actual_execution_alignment": {
                "status": "ok",
                "checked_execution_day_count": 25,
                "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
            },
        },
        "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
        "rolling_research_account_evidence": _continuous_account_evidence(),
    }
    prior_identity = {
        "trader_type": "trend",
        "as_of_date": "2026-07-16",
        "seed": 101,
        "repeat_group_id": "batch:trend:formal",
        "candidate_snapshot_path": "candidate.json",
        "candidate_snapshot_as_of_date": "2026-07-16",
        "selection_identity": {
            "prepared_training_data_identity": _prepared_training_identity(),
            "training_policy_config_snapshot": _training_policy_snapshot(),
            "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
            "candidate_snapshot_kind": "formal_selector_snapshot_selected_symbols_v1",
            "candidate_snapshot_as_of_date": "2026-07-16",
            "broad_symbols_hash": "broad-v1",
            "fine_symbols_hash": "fine-v1",
            "broad_symbol_count": 8,
            "fine_symbol_count": 8,
            "fine_selection_policy": {"mode": "candidate_order_prefix_then_seeded_backfill"},
            "active_symbol_permutation_policy": "episode_static_v1",
            "observation_schema_version": "obs-v1",
            "observation_feature_set_id": "features-v1",
        },
        "incumbent_artifact_id": "incumbent-artifact",
    }
    # A same-pool repeat may materialize the same immutable candidate content
    # under a different run-local path.  The path is provenance, not selection
    # semantics, and must not block an otherwise identical repeat.
    current_identity = {
        **prior_identity,
        "seed": 102,
        "candidate_snapshot_path": "repeat-2/candidate.json",
        "selection_identity": dict(prior_identity["selection_identity"]),
    }
    if current_semantics != RL_SERVING_DATE_SEMANTICS or prior_semantics != RL_SERVING_DATE_SEMANTICS:
        current_compare = dict(compare)
        prior_compare = dict(compare)
        for payload, semantics in ((current_compare, current_semantics), (prior_compare, prior_semantics)):
            if semantics is None:
                payload.pop("rl_serving_date_semantics")
            else:
                payload["rl_serving_date_semantics"] = semantics
        blocked = _evaluate_policy_raw_promotion_decision(
            challenger_artifact_id="candidate-seed-2",
            policy_raw_compare=current_compare,
            relative_cross_seed_context={
                "confirmation_required": True,
                "promotion_final": True,
                "current": current_identity,
                "prior": {
                    "provenance": "batch_policy_raw_repeat_result_v2",
                    "identity": prior_identity,
                    "policy_raw_compare": prior_compare,
                },
            },
        )
        assert blocked["promoted"] is False
        expected_reason = (
            "policy_raw_serving_date_semantics_invalid"
            if current_semantics != RL_SERVING_DATE_SEMANTICS
            else "policy_raw_cross_seed_rl_serving_date_semantics_mismatch"
        )
        assert expected_reason in blocked["decision_reasons"]
        return
    first = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-1",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": False,
            "current": {**current_identity, "seed": 101},
        },
    )
    assert first["promoted"] is False
    assert first["reason"] == "policy_raw_repeat_not_final"
    assert first["decision_reasons"] == ["policy_raw_repeat_not_final"]

    second = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert second["promoted"] is True, second
    assert second["promotion_authority"] == "paired_policy_raw"

    recent_facts = {
        "freshness_status": "ok",
        "preflight_status": "success",
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "latest_mature_trading_day": "2026-08-20",
        "evaluation_end": "2026-08-20",
            "evaluation_window_start": "2026-07-17",
            "training_as_of_date": "2026-07-16",
        "trading_day_lag": 0,
        "max_trading_day_lag": 3,
        "calendar_trading_days": ["2026-08-20"],
        "selection_policy": "pre_registered_single_candidate",
    }
    recent_compare = {
        **compare,
        "compare_window_start": "2026-07-17",
        "compare_window_end": "2026-08-20",
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": recent_facts,
        "compare_summary": {
            **compare["compare_summary"],
            "window_end": "2026-08-20",
            "promotion_metric_scope_facts": recent_facts,
        },
    }
    recent_decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=recent_compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": recent_compare,
            },
        },
    )
    assert recent_decision["promoted"] is True, recent_decision
    assert recent_decision["promotion_authority"] == "paired_policy_raw"

    stale_recent = {
        **recent_compare,
        "promotion_metric_scope_facts": {**recent_facts, "trading_day_lag": 4},
    }
    stale_decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=stale_recent,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": stale_recent,
            },
        },
    )
    assert stale_decision["promoted"] is False
    assert "policy_raw_recent_fair25d_freshness_invalid" in stale_decision["decision_reasons"]

    overlap_compare = {
        **compare,
        "promotion_metric_scope": "overlap_diagnostic",
    }
    overlap_second = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=overlap_compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(overlap_compare),
            },
        },
    )
    assert overlap_second["promoted"] is False
    assert overlap_second["reason"] == "policy_raw_compare_requires_recent_fair25d"

    fallback_compare = {
        **compare,
        "evidence_source": "research_paired_fair25d_fallback",
    }
    fallback_decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=fallback_compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(fallback_compare),
            },
        },
    )
    assert fallback_decision["promoted"] is False
    assert fallback_decision["reason"] == "policy_raw_compare_fallback_evidence_not_promotable"

    mismatched = dict(compare)
    mismatched["account_seed_content_digest"] = "other-account"
    blocked = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=mismatched,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert blocked["promoted"] is False
    assert "policy_raw_cross_seed_account_seed_content_digest_mismatch" in blocked["decision_reasons"]

    selection_mismatch = dict(current_identity)
    selection_mismatch["selection_identity"] = {
        **current_identity["selection_identity"],
        "fine_symbols_hash": "fine-v2",
    }
    blocked_selection_mismatch = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=compare,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": selection_mismatch,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(compare),
            },
        },
    )
    assert blocked_selection_mismatch["promoted"] is False
    assert "policy_raw_cross_seed_selection_identity_mismatch" in blocked_selection_mismatch[
        "decision_reasons"
    ]

    legacy_static_account = dict(compare)
    legacy_static_account.pop("rolling_research_account_evidence")
    static_blocked = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-2",
        policy_raw_compare=legacy_static_account,
        relative_cross_seed_context={
            "confirmation_required": True,
            "promotion_final": True,
            "current": current_identity,
            "prior": {
                "provenance": "batch_policy_raw_repeat_result_v2",
                "identity": prior_identity,
                "policy_raw_compare": dict(legacy_static_account),
            },
        },
    )
    assert static_blocked["promoted"] is False
    assert "prior_policy_raw_rolling_account_not_ready" in static_blocked[
        "decision_reasons"
    ]


def test_policy_raw_promotion_rejects_single_seed_even_when_raw_winner() -> None:
    decision = _evaluate_policy_raw_promotion_decision(
        challenger_artifact_id="candidate-seed-1",
        policy_raw_compare={
            "status": "ready",
            "winner": "challenger",
            "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
            "incumbent_artifact_id": "incumbent-artifact",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
        relative_cross_seed_context=None,
    )

    assert decision["promoted"] is False
    assert "policy_raw_cross_seed_confirmation_required" in decision["decision_reasons"]


def _require_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_float(value: object) -> float:
    assert isinstance(value, int | float)
    return float(value)


def test_formal_reference_trading_days_falls_back_to_local_calendar_ssot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    rows = ["cal_date,is_open"]
    for day in range(1, 32):
        rows.append(f"202607{day:02d},{0 if day in {4, 5, 11, 12, 18, 19, 25, 26} else 1}")
    calendar_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    out = _resolve_formal_reference_trading_days(as_of_date="2026-07-31", horizon_days=20)

    assert len(out) == 20
    assert out[-1] == "2026-07-31"
    assert "2026-07-25" not in out


def test_formal_reference_trading_days_accepts_compact_metadata_date(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    calendar_path = tmp_path / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    rows = ["cal_date,is_open"]
    for day in range(1, 32):
        rows.append(f"202607{day:02d},{0 if day in {4, 5, 11, 12, 18, 19, 25, 26} else 1}")
    calendar_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    out = _resolve_formal_reference_trading_days(as_of_date="20260731", horizon_days=20)

    assert len(out) == 20
    assert out[-1] == "2026-07-31"


def test_formal_reference_trading_days_resolves_repository_calendar_outside_repo_cwd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository_root = tmp_path / "repository"
    fake_module_path = repository_root / "zservices" / "training" / "runtime.py"
    fake_module_path.parent.mkdir(parents=True)
    calendar_path = repository_root / "trad_data" / "unified" / "trading_calendar.csv"
    calendar_path.parent.mkdir(parents=True)
    rows = ["cal_date,is_open"]
    for day in range(1, 32):
        rows.append(f"202607{day:02d},{0 if day in {4, 5, 11, 12, 18, 19, 25, 26} else 1}")
    calendar_path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    outside_cwd = tmp_path / "outside"
    outside_cwd.mkdir()
    monkeypatch.chdir(outside_cwd)
    monkeypatch.setattr(eval_flow_helpers, "__file__", str(fake_module_path))

    out = _resolve_formal_reference_trading_days(as_of_date="2026-07-31", horizon_days=20)

    assert len(out) == 20
    assert out[-1] == "2026-07-31"


@pytest.mark.parametrize(
    ("challenger_selector", "incumbent_selector", "challenger_account", "incumbent_account", "status", "reason"),
    [
        ("selector", "selector", "account", "account", "ok", ""),
        ("", "selector", "account", "account", "error", "formal_reference_paired_input_digest_missing"),
        (
            "selector_a",
            "selector_b",
            "account",
            "account",
            "error",
            "formal_reference_paired_input_digest_mismatch",
        ),
    ],
)
def test_formal_reference_paired_input_digests_fail_closed(
    challenger_selector: str,
    incumbent_selector: str,
    challenger_account: str,
    incumbent_account: str,
    status: str,
    reason: str,
) -> None:
    result = _validate_formal_reference_paired_input_digests(
        challenger_frozen_inputs={
            "selector_snapshot": {"content_digest": challenger_selector},
            "account_seed": {"content_digest": challenger_account},
        },
        incumbent_frozen_inputs={
            "selector_snapshot": {"content_digest": incumbent_selector},
            "account_seed": {"content_digest": incumbent_account},
        },
        challenger_account_contract={
            "status": "ok",
            "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
        incumbent_account_contract={
            "status": "ok",
            "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        },
        challenger_execution_evidence=_paired_execution_evidence(),
        incumbent_execution_evidence=_paired_execution_evidence(incumbent=True),
    )

    assert result["status"] == status
    assert str(result.get("reason") or "") == reason


@pytest.mark.parametrize("case", [
    "normal", "missing", "bad_hash", "both_bad_hash", "daily", "limit", "suspend", "calendar", "fee",
    "actual_incomplete", "actual_short",
])
def test_paired_input_digests_require_equal_actual_execution_conditions(case: str) -> None:
    frozen = {"selector_snapshot": {"content_digest": "selector"}, "account_seed": {"content_digest": "account"}}
    contract = {"status": "ok", "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION}
    result = _validate_formal_reference_paired_input_digests(
        challenger_frozen_inputs=frozen, incumbent_frozen_inputs=frozen,
        challenger_account_contract=contract, incumbent_account_contract=contract,
        challenger_execution_evidence=_paired_execution_evidence(case),
        incumbent_execution_evidence=_paired_execution_evidence(case, incumbent=True),
    )
    if case == "normal":
        assert result["status"] == "ok"
        assert result["shared_execution_condition_identity"] == _paired_execution_evidence()["shared_execution_condition_identity"]
    else:
        assert result["status"] == "error"
        expected_reason = (
            "formal_reference_execution_condition_identity_invalid" if case in {"missing", "bad_hash", "both_bad_hash"}
            else "formal_reference_actual_execution_alignment_invalid" if case in {"actual_incomplete", "actual_short"}
            else "formal_reference_execution_condition_identity_mismatch"
        )
        assert result["reason"] == expected_reason


@pytest.mark.parametrize("case", ["same", "both_missing", "missing", "different", "bad_hash", "both_bad_hash"])
def test_paired_snapshot_receipts_require_original_equal_generation(case: str) -> None:
    challenger = {**_paired_execution_evidence(), "compare_window_start": "2026-06-01", "compare_window_end": "2026-06-22"}
    incumbent = {**_paired_execution_evidence(incumbent=True), "compare_window_start": "2026-06-01", "compare_window_end": "2026-06-22"}
    if case != "both_missing":
        incumbent["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt("2026-06-22")
        if case != "missing":
            challenger["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(
                "2026-06-22", generation="next" if case == "different" else "initial",
            )
    for evidence in (challenger, incumbent) if case == "both_bad_hash" else (challenger,):
        if case in {"bad_hash", "both_bad_hash"}:
            _require_mapping(evidence["evaluation_snapshot_input_receipt"])
            evidence["evaluation_snapshot_input_receipt"]["content_digest"] = "0" * 64
    frozen = {"selector_snapshot": {"content_digest": "selector"}, "account_seed": {"content_digest": "account"}}
    contract = {"status": "ok", "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION}
    result = _validate_formal_reference_paired_input_digests(
        challenger_frozen_inputs=frozen, incumbent_frozen_inputs=frozen,
        challenger_account_contract=contract, incumbent_account_contract=contract,
        challenger_execution_evidence=challenger, incumbent_execution_evidence=incumbent,
    )
    if case in {"same", "both_missing"}:
        assert result["status"] == "ok"
        if case == "same":
            assert result["evaluation_snapshot_input_receipt"] == incumbent["evaluation_snapshot_input_receipt"]
        else:
            assert not result.get("evaluation_snapshot_input_receipt")
    else:
        assert result["status"] == "error"
        assert result["reason"] == (
            "formal_reference_snapshot_input_receipt_mismatch" if case == "different"
            else "formal_reference_snapshot_input_receipt_invalid"
        )


def test_batch_summary_prefers_matching_sidecar_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text("{}\n", encoding="utf-8")
    request_payload = {"trader_type": "trend", "as_of_date": "2026-06-26", "runtime_channel": "demo"}
    request_path = sidecar_dir / "formal_reference_eval_request.json"
    request_path.write_text(json.dumps(request_payload), encoding="utf-8")
    request_sha256 = hashlib.sha256(
        json.dumps(request_payload, ensure_ascii=True, sort_keys=True).encode("utf-8")
    ).hexdigest()
    (sidecar_dir / "formal_reference_eval_result.json").write_text(
        json.dumps(
            {
                "request_sha256": request_sha256,
                "status": "executed",
                "compare_summary": {
                    "recent_profitability_after_fee": 0.12,
                    "diagnostics_state": {
                        "window_start": "2026-05-22",
                        "window_end": "2026-06-26",
                        "plan_coverage_ratio": 1.0,
                        "trade_count": 7,
                    },
                },
                "incumbent_compare_candidate": {
                    "summary": {
                        "recent_profitability_after_fee": 0.05,
                        "diagnostics_state": {
                            "window_start": "2026-05-22",
                            "window_end": "2026-06-26",
                            "plan_coverage_ratio": 1.0,
                            "trade_count": 8,
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.chdir(tmp_path)
    out = _load_formal_current_compare_summary(
        result_node={
            "manifest_path": str(manifest_path),
            "promotion_decision": {"decision": "keep_incumbent", "reason": "research_only"},
        }
    )

    assert out["source"] == "formal_reference_sidecar_result"
    assert _require_float(_require_mapping(out["challenger"])["total_return"]) == 0.12
    assert _require_float(_require_mapping(out["incumbent"])["total_return"]) == 0.05


def test_post_eval_compare_summary_marks_engine_family_and_policy_raw_pending() -> None:
    eval_metrics = {
        "profitability_mean": 0.12,
        "profitability_after_fee": 0.08,
        "risk_adjusted_return_mean": 0.2,
        "max_drawdown_mean": -0.04,
        "win_rate_mean": 0.55,
        "trade_win_rate_mean": 0.58,
        "cost_diagnostics": {
            "status": "ready",
            "estimated_fees_ratio_of_notional": {
                "realistic_with_min_commission": 0.01,
            },
        },
        "action_diagnostics": {
            "diagnostics_state": {
                "status": "ready",
            }
        },
    }
    recent_eval_metrics = dict(eval_metrics)

    result = _build_post_eval_gate_and_compare_payloads(
        eval_metrics=eval_metrics,
        recent_eval_metrics=recent_eval_metrics,
        trader_window_eval_metrics={},
        trader_window_band_eval_metrics={},
        trader_type="explorer",
        meta={},
        compare_cfg={"weights": {}},
        min_profitability=0.001,
        min_win_rate=0.01,
        build_eval_compare_summary_fn=_build_eval_compare_summary,
        compute_compare_score_fn=lambda summary, cfg: 1.23,
        build_eval_summary_payload_fn=lambda **kwargs: dict(kwargs["eval_metrics"]),
        curriculum_plan={},
    )

    challenger_compare_summary = _require_mapping(result[6])
    policy_raw_compare = _require_mapping(challenger_compare_summary["policy_raw_compare"])
    evaluation_alignment_review = _require_mapping(challenger_compare_summary["evaluation_alignment_review"])
    assert challenger_compare_summary["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        challenger_compare_summary["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert policy_raw_compare["status"] == "pending_contract_generation"
    assert (
        policy_raw_compare["reason"]
        == "research_only_policy_raw_compare_sidecar_contract_pending"
    )
    assert evaluation_alignment_review["status"] == "production_reference_pending"
    assert (
        evaluation_alignment_review["sorting_guidance"]
        == "do_not_read_sb3_rollout_compare_score_as_policy_raw_money_equivalent"
    )


def test_apply_completed_manifest_metadata_mirrors_eval_alignment_fields() -> None:
    manifest_metadata: dict[str, object] = {}
    runtime_metadata: dict[str, object] = {}
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {
            "status": "pending_contract_generation",
            "reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    _apply_completed_manifest_metadata(
        manifest_metadata=manifest_metadata,
        runtime_metadata=runtime_metadata,
        learned_fields_artifact_path=Path("runtime_data/tmp/demo.json"),
        learning_fields_shadow_summary={},
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        promotion_decision={},
        bootstrap_incumbent_decision={},
        disable_incumbent_resolution=False,
    )

    assert manifest_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert runtime_metadata["evaluation_engine_family"] == "sb3_rollout_env"
    assert (
        manifest_metadata["production_reference_engine_family"]
        == "unified_training_evaluator_real_daily_backtest"
    )
    assert manifest_metadata["policy_raw_compare"] == challenger_compare_summary["policy_raw_compare"]
    assert runtime_metadata["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


def test_extract_evaluation_alignment_metadata_contract_is_typed() -> None:
    hints = get_type_hints(_extract_evaluation_alignment_metadata)
    out = _extract_evaluation_alignment_metadata(
        {
            "evaluation_engine_family": "sb3_rollout_env",
            "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
            "policy_raw_compare": {"status": "pending_contract_generation"},
            "evaluation_alignment_review": {"status": "production_reference_pending"},
        }
    )

    assert hints["return"].__name__ == "EvaluationAlignmentMetadata"
    assert out == {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {"status": "pending_contract_generation"},
        "evaluation_alignment_review": {"status": "production_reference_pending"},
    }


def test_artifact_save_metadata_payload_includes_eval_alignment_fields() -> None:
    challenger_compare_summary = {
        "evaluation_engine_family": "sb3_rollout_env",
        "production_reference_engine_family": "unified_training_evaluator_real_daily_backtest",
        "policy_raw_compare": {
            "status": "pending_contract_generation",
            "reason": "research_only_policy_raw_compare_sidecar_contract_pending",
        },
        "evaluation_alignment_review": {
            "status": "production_reference_pending",
            "facts_only": True,
        },
    }

    payload = _build_artifact_save_metadata_payload(
        trainer="trader_rl_runtime",
        trader_type="explorer",
        run_id="demo_run",
        as_of_date="2026-06-22",
        window_days=20,
        seed=1,
        stage="broad_then_fine",
        algo="PPO",
        algo_cfg={},
        broad_stats={},
        fine_stats={},
        manifest_path=Path("runtime_data/training_runs/demo_run/manifest.json"),
        training_mode="baseline",
        parent_artifact_id=None,
        parent_trader_type=None,
        incumbent_artifact_id_before_run=None,
        optimization_context={},
        compatibility_signature={},
        shadow_reset_policy={},
        training_budget_effective={},
        curriculum_window_plan={},
        challenger_compare_summary=challenger_compare_summary,
        challenger_compare_score=0.5,
        compare_score_formula={},
        promotion_decision={},
        quality_gate={},
        evidence_gate={},
        warm_start={},
        disable_incumbent_resolution=False,
    )

    assert payload["evaluation_engine_family"] == "sb3_rollout_env"
    assert payload["production_reference_engine_family"] == "unified_training_evaluator_real_daily_backtest"
    assert payload["policy_raw_compare"] == challenger_compare_summary["policy_raw_compare"]
    assert payload["evaluation_alignment_review"] == challenger_compare_summary["evaluation_alignment_review"]


@pytest.mark.parametrize("scope,missing", [
    ("challenger", ""), ("incumbent", ""), ("both", ""), ("default", ""),
    ("snapshot", ""), ("challenger", "model"), ("challenger", "metadata"),
    ("challenger", "both"), ("incumbent", "model"), ("incumbent", "metadata"),
    ("incumbent", "both"),
])
def test_sidecar_artifact_identity_uses_serving_store_without_same_id_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scope: str, missing: str,
) -> None:
    from zinfra.persistence.filesystem_model_persistence import FileSystemModelPersistence
    from zinfra.persistence.model_persistence_factory import ModelPersistenceFactory
    from zservices.trading import production_aligned_replay_service as replay
    from zservices.training import rl_serving_runtime as serving

    monkeypatch.chdir(tmp_path)
    _patch_formal_reference_preroll(monkeypatch)
    run_dir = tmp_path / "runtime_data/training_runs/candidate"
    run_dir.mkdir(parents=True)
    manifest = run_dir / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "run_id": "candidate",
                "trader_type": "trend",
                "as_of_date": "2026-10-16",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
            }
        ),
        encoding="utf-8",
    )
    challenger_base = run_dir / "model_artifacts"
    incumbent_base = tmp_path / "incumbent_artifacts"
    formal = FileSystemModelPersistence(base_dir=tmp_path / "models", auto_backup=False)
    challenger_store = FileSystemModelPersistence(base_dir=challenger_base, auto_backup=False)
    incumbent_store = FileSystemModelPersistence(base_dir=incumbent_base, auto_backup=False)
    candidate_id = "trend_candidate"
    incumbent_id = "trend_old"
    formal.save_model({"role": "formal-shadow"}, candidate_id, {"metadata_state": "final"})
    formal.save_model({"role": "formal-incumbent"}, incumbent_id, {"metadata_state": "final"})
    challenger_store.save_model({"role": "isolated-challenger"}, candidate_id, {"metadata_state": "final"})
    incumbent_store.save_model({"role": "isolated-incumbent"}, incumbent_id, {"metadata_state": "final"})
    candidate_metadata = json.dumps(
        {
            "run_id": "candidate",
            "trader_type": "trend",
            "as_of_date": "2026-10-16",
            "model_id": candidate_id,
            "metadata_state": "final",
        }
    )
    formal.get_metadata_path(candidate_id).write_text(candidate_metadata, encoding="utf-8")
    challenger_store.get_metadata_path(candidate_id).write_text(candidate_metadata, encoding="utf-8")
    missing_store = incumbent_store if scope == "incumbent" else challenger_store
    missing_id = incumbent_id if scope == "incumbent" else candidate_id
    if missing in {"model", "both"}:
        missing_store.get_model_path(missing_id).unlink()
    if missing in {"metadata", "both"}:
        missing_store.get_metadata_path(missing_id).unlink()
    if scope == "snapshot":
        artifact_dir = tmp_path / "runtime_data/model_snapshots/rl_trader/trend/old/artifact"
        artifact_dir.mkdir(parents=True)
        formal.get_model_path(incumbent_id).replace(artifact_dir / f"{incumbent_id}.zip")
        formal.get_metadata_path(incumbent_id).replace(artifact_dir / f"{incumbent_id}.json")
        for trader in ("stable", "opportunistic", "explorer"):
            other_dir = tmp_path / f"runtime_data/model_snapshots/rl_trader/{trader}/old/artifact"
            other_dir.mkdir(parents=True)
            for suffix in ("zip", "json"):
                name = f"{incumbent_id}.{suffix}"
                (other_dir / name).write_bytes((artifact_dir / name).read_bytes())
    incumbent_entry = {"artifact_id": incumbent_id, "run_id": "old-run",
                       "manifest_path": str(manifest), "signature": {"observation": "v11"}}
    if scope in {"incumbent", "both"}:
        incumbent_entry["model_artifact_store_base_dir"] = str(incumbent_base)
    registry = tmp_path / "runtime_data/trader_rl_incumbent_registry.json"
    registry.write_text(json.dumps({"incumbents": {
        trader: dict(incumbent_entry) for trader in ("stable", "trend", "opportunistic", "explorer")
    }}), encoding="utf-8")
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_current_selector_snapshot_root", lambda **kwargs: {
        "status": "ok", "stock_selector_version_id": "selector-fixture",
        "snapshot_root": str(tmp_path / "selector"), "stock_selector_model_path_by_trader": {},
    })
    # The selector is outside this path test; no live registry is read.
    monkeypatch.setattr("zservices.trading.production_aligned_replay_service._build_stock_selector_snapshot",
                        lambda: {"version_id": "selector-fixture"})
    explicit_challenger_base = str(challenger_base) if scope in {"challenger", "both"} else ""
    original = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in tmp_path.rglob("*") if p.is_file()}
    monkeypatch.delenv("MODEL_BASE_DIR", raising=False)

    class IsolatedModelPersistenceFactory(ModelPersistenceFactory):
        # Cache keys outlive the tmp_path unless the factory is scoped to this case.
        _instances = {}
        _default_config = {
            **ModelPersistenceFactory.get_config_template(),
            "filesystem": {"base_dir": str(tmp_path / "models"), "compress_models": True, "auto_backup": False},
        }

    monkeypatch.setattr(serving, "resolve_model_persistence_factory", lambda: IsolatedModelPersistenceFactory)
    for _ in range(2):
        result = _build_formal_reference_eval_sidecar_contract(
            run_dir=run_dir, run_id="candidate", trader_type="trend", as_of_date="2026-10-16",
            artifact_id=candidate_id, challenger_compare_summary={}, challenger_compare_score=0.0,
            promotion_decision={}, compatibility_signature={"observation": "v11"},
            fair25d_trading_days=_fair25_days("2026-10-16"),
            model_artifact_store_base_dir=explicit_challenger_base,
        )
        assert result["status"] == "planned"
        challenger = json.loads(Path(str(result["challenger_current_incumbents_snapshot_path"])).read_text())
        incumbent = json.loads(Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text())
        override = json.loads(Path(str(result["registry_override_path"])).read_text())
        expected_store = challenger_store if explicit_challenger_base else formal
        expected_path = expected_store.get_model_path(candidate_id)
        serving_path = serving._resolve_filesystem_model_path(artifact_id=candidate_id, entry=override["incumbents"]["trend"])
        assert serving_path == expected_path
        candidate_row = challenger["rl_incumbents"]["by_trader"]["trend"]
        assert Path(candidate_row["model_content_identity"]["path"]).resolve() == expected_path.resolve()
        assert Path(candidate_row["metadata_content_identity"]["path"]).resolve() == expected_store.get_metadata_path(candidate_id).resolve()
        candidate_missing = bool(missing and scope == "challenger")
        assert candidate_row["status"] == ("missing" if candidate_missing else "ok")
        if not candidate_missing:
            assert candidate_row["model_content_identity"]["content_digest"] == hashlib.sha256(expected_path.read_bytes()).hexdigest()
            assert candidate_row["metadata_content_identity"]["content_digest"] == hashlib.sha256(expected_store.get_metadata_path(candidate_id).read_bytes()).hexdigest()
        incumbent_row = incumbent["rl_incumbents"]["by_trader"]["trend"]
        if scope in {"incumbent", "both"}:
            assert incumbent_row["model_content_identity"]["path"] == str(incumbent_store.get_model_path(incumbent_id))
            assert incumbent_row["metadata_content_identity"]["path"] == str(incumbent_store.get_metadata_path(incumbent_id))
            assert serving._resolve_filesystem_model_path(artifact_id=incumbent_id, entry=incumbent_entry) == incumbent_store.get_model_path(incumbent_id)
            if not missing:
                assert incumbent_row["model_content_identity"]["content_digest"] == hashlib.sha256(incumbent_store.get_model_path(incumbent_id).read_bytes()).hexdigest()
                assert incumbent_row["metadata_content_identity"]["content_digest"] == hashlib.sha256(incumbent_store.get_metadata_path(incumbent_id).read_bytes()).hexdigest()
        elif scope == "snapshot":
            assert Path(incumbent_row["model_content_identity"]["path"]).resolve() == artifact_dir / f"{incumbent_id}.zip"
        assert incumbent_row["status"] == ("missing" if missing and scope == "incumbent" else "ok")
        for lane_key, expected_missing in (
            ("challenger", candidate_missing or bool(missing and scope == "incumbent")),
            ("incumbent", bool(missing and scope == "incumbent")),
        ):
            snapshot, _ = replay._load_current_incumbents_snapshot_override(
                override_path=str(result[f"{lane_key}_current_incumbents_snapshot_path"]),
                runtime_channel="research_artifact_path_contract",
            )
            issues = [issue for issue in replay._validate_current_incumbents(snapshot) if issue.startswith("rl_incumbent")]
            assert bool(issues) == expected_missing
    assert all(hashlib.sha256(p.read_bytes()).hexdigest() == digest for p, digest in original.items())


def test_formal_reference_sidecar_contract_generates_registry_override_and_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "updated_at_utc": "2026-06-22T00:00:00+00:00",
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="explorer",
        as_of_date="2026-06-22",
        artifact_id="explorer_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={
            "observation_schema_version": "d1_observation_v11_global_market_env_candidate"
        },
        fair25d_trading_days=_fair25_days("2026-06-22"),
        model_artifact_store_base_dir="runtime_data/research/optuna/s_demo/t000/model_artifacts",
    )

    assert result["status"] == "planned"
    request_path = Path(str(result["request_path"]))
    registry_override_path = Path(str(result["registry_override_path"]))
    assert request_path.exists()
    assert registry_override_path.exists()

    request_payload = json.loads(request_path.read_text(encoding="utf-8"))
    registry_override_payload = json.loads(registry_override_path.read_text(encoding="utf-8"))
    assert request_payload["replay_mode"] == "rebuild_all_with_current_incumbents"
    assert request_payload["alignment_mode"] == "formal-current"
    assert "research_experiment_flags" not in request_payload
    assert request_payload["horizons"] == [25]
    assert request_payload["start_date"] == _fair_replay_days("2026-06-22")[0]
    assert request_payload["selected_trading_days"] == _fair25_days("2026-06-22")
    assert request_payload["evaluation_trading_days"] == _fair25_days("2026-06-22")
    assert request_payload["replay_trading_days"] == _fair_replay_days("2026-06-22")
    assert request_payload["replay_preroll_date"] == _fair_replay_days("2026-06-22")[0]
    assert request_payload["evaluation_window_start"] == _fair25_days("2026-06-22")[0]
    assert request_payload["evaluation_window_end"] == "2026-06-22"
    assert request_payload["research_initial_cash"] == 200000.0
    assert request_payload["account_snapshot_source"] == "run_isolated_research_200k_generated"
    assert request_payload["trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "challenger").as_posix()
    )
    assert request_payload["incumbent_trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "incumbent").as_posix()
    )
    assert result["requested_horizons"] == [25]
    assert request_payload["trader_rl_serving_registry_override_path"] == str(
        registry_override_path.as_posix()
    )
    assert registry_override_payload["incumbents"]["explorer"]["artifact_id"] == "explorer_candidate_artifact"
    assert registry_override_payload["incumbents"]["explorer"]["model_artifact_store_base_dir"] == (
        "runtime_data/research/optuna/s_demo/t000/model_artifacts"
    )
    incumbent_registry_payload = json.loads(
        Path(str(result["incumbent_registry_override_path"])).read_text(encoding="utf-8")
    )
    assert incumbent_registry_payload["incumbents"]["explorer"]["artifact_id"] == "explorer_old"
    challenger_snapshot = json.loads(
        Path(str(result["challenger_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    incumbent_snapshot = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    assert challenger_snapshot["paired_lane"] == "challenger"
    assert incumbent_snapshot["paired_lane"] == "incumbent"
    assert challenger_snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == (
        "explorer_candidate_artifact"
    )
    assert incumbent_snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == "explorer_old"


def test_formal_reference_sidecar_freezes_selector_and_incumbents_for_both_lanes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "manifest.json").write_text("{}", encoding="utf-8")
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "updated_at_utc": "2026-07-20T00:00:00+00:00",
                "incumbents": {
                    trader: {
                        "artifact_id": f"{trader}_frozen",
                        "run_id": f"{trader}_frozen_run",
                        "manifest_path": str(run_dir / "manifest.json"),
                        "signature": {"schema": "v10", "trader": trader},
                    }
                    for trader in ("stable", "trend", "opportunistic", "explorer")
                },
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_frozen_20260720",
            "stock_selector_model_path_by_trader": {
                trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
                for trader in ("stable", "trend", "opportunistic", "explorer")
            },
        },
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_account_seed_root",
        lambda **_: "",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {
            "account_snapshot_root": "runtime_data/research_accounts/demo",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    recovery_dir = run_dir / "formal_reference_eval" / "recovery_attempts" / "recovery_001"
    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="opportunistic",
        as_of_date="2026-06-22",
        artifact_id="opportunistic_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
        sidecar_dir_override=recovery_dir,
    )

    assert Path(str(result["request_path"])).parent == recovery_dir
    assert not (run_dir / "formal_reference_eval" / "formal_reference_eval_request.json").exists()
    challenger_registry = json.loads(
        Path(str(result["registry_override_path"])).read_text(encoding="utf-8")
    )
    assert challenger_registry["incumbents"]["opportunistic"]["manifest_path"] == str(
        (run_dir / "manifest.json").as_posix()
    )
    incumbent = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    challenger = json.loads(
        Path(str(result["challenger_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    for snapshot in (incumbent, challenger):
        assert snapshot["stock_selector"]["version_id"] == "selector_frozen_20260720"
        assert snapshot["stock_selector"]["model_path_by_trader"]["opportunistic"] == (
            "/app/models/stock_selection_lgbm_ranker/opportunistic.pkl"
        )
        assert snapshot["rl_incumbents"]["by_trader"]["stable"]["artifact_id"] == "stable_frozen"
        assert snapshot["rl_incumbents"]["by_trader"]["trend"]["artifact_id"] == "trend_frozen"
        assert snapshot["rl_incumbents"]["by_trader"]["explorer"]["artifact_id"] == "explorer_frozen"
    assert incumbent["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_frozen"
    )
    assert challenger["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_candidate"
    )
    assert challenger["rl_incumbents"]["by_trader"]["opportunistic"]["status"] == "missing"
    assert challenger["rl_incumbents"]["status"] == "error"
    assert "opportunistic" in challenger["rl_incumbents"]["missing_traders"]


def test_rebuilt_formal_reference_selector_root_keeps_per_trader_model_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    candidate_path = tmp_path / "candidate.json"
    model_paths = {
        trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"model_path": model_path}}
                    for trader, model_path in model_paths.items()
                }
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        lambda **_: {
            "status": "ok",
            "snapshot_root": str((tmp_path / "rebuilt").as_posix()),
            "stock_selector_version_id": "selector-v1",
            "selector_identity_scope": "trader_model_path",
            "stock_selector_model_path": model_paths["explorer"],
            "stock_selector_model_path_by_trader": model_paths,
        },
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str((tmp_path / "missing").as_posix()),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=tmp_path / "rebuilt",
        trader_type="explorer",
    )

    assert result["status"] == "ok"
    assert result["stock_selector_model_path_by_trader"] == model_paths


@pytest.mark.parametrize("source_root_declared", [True, False])
def test_explicit_isolated_root_cannot_be_bypassed_by_valid_canonical_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    source_root_declared: bool,
) -> None:
    source_root = tmp_path / "canonical"
    source_root.mkdir()
    source_snapshot = source_root / "2026-07-31_stock_selection_by_trader.json"
    source_snapshot.write_text("{}\n", encoding="utf-8")
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    "explorer": {
                        "diagnostics": {"model_path": "/app/models/explorer.pkl"}
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    isolated_root = tmp_path / "isolated"
    rebuild_calls: list[dict[str, object]] = []
    frozen_selector = {"status": "ready", "selector_version_id": "selector-v1", "model_path_by_trader": {"explorer": "/app/models/explorer.pkl"}}
    monkeypatch.setattr(
        eval_flow_helpers,
        "_validate_formal_reference_selector_snapshot_root",
        lambda **_kwargs: {
            "status": "ok",
            "stock_selector_model_path_by_trader": {
                "explorer": "/app/models/explorer.pkl"
            },
        },
    )

    def _rebuild(**kwargs: object) -> dict[str, object]:
        rebuild_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "snapshot_root": str(isolated_root / "fingerprint"),
            "stock_selector_model_path_by_trader": {
                "explorer": "/app/models/explorer.pkl"
            },
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        _rebuild,
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path),
            "expected_stock_selector_version_id": "selector-v1",
            **({"source_snapshot_root": str(source_root)} if source_root_declared else {}),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=isolated_root,
        trader_type="explorer",
        selector_replay_identity=frozen_selector,
    )

    assert len(rebuild_calls) == 1
    assert rebuild_calls[0]["snapshot_root"] == isolated_root
    assert rebuild_calls[0]["selector_replay_identity"] == frozen_selector
    assert result["snapshot_root"] == str(isolated_root / "fingerprint")


@pytest.mark.parametrize("frozen", [False, True])
def test_formal_reference_rebuild_uses_request_fingerprint_subdirectory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    frozen: bool,
) -> None:
    import config.path_manager as path_manager_module
    import zservices.trading.replay.index_service as replay_service

    base_root = tmp_path / "selector_snapshots"
    base_root.mkdir()
    (base_root / "legacy_snapshot.json").write_text("{}\n", encoding="utf-8")
    identity = {
        "alignment_mode": "formal-current",
        "trading_days": ["2026-08-25"],
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "request": "fixture",
    }
    fingerprint = replay_service.calculate_stock_selection_replay_fingerprint(
        cast(dict[str, object], identity)
    )
    captured: dict[str, object] = {}
    frozen_identity: dict[str, object] = {
        "status": "ready", "selector_version_id": "selector-v1",
        "selector_config": {"fixture": "frozen"},
        "candidate_generation_config": {"fixture": "frozen-candidate"},
    }

    class _PathManager:
        def get_data_dir(self) -> str:
            return str(tmp_path / "unified")

    monkeypatch.setattr(path_manager_module, "get_path_manager", lambda: _PathManager())
    monkeypatch.setattr("zinfra.di.bootstrap.get_container", lambda: object())
    monkeypatch.setattr(
        "zinfra.di.service_bootstrap.bootstrap_services",
        lambda _container: None,
    )
    monkeypatch.setattr(
        "zservices.data.unified_symbol_service.get_unified_symbol_service",
        lambda: object(),
    )
    def _identity(**kwargs: object) -> dict[str, object]:
        assert kwargs.get("selector_replay_identity") == (frozen_identity if frozen else None)
        return dict(identity)

    monkeypatch.setattr(replay_service, "build_formal_current_replay_request_identity", _identity)

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        return {"success": True, "failed_days": 0, "written": {"sl": 1}}

    monkeypatch.setattr(replay_service, "replay_stock_selection_history_for_days", _fake_replay)
    monkeypatch.setattr(
        eval_flow_helpers,
        "_validate_formal_reference_selector_snapshot_root",
        lambda **kwargs: {
            "status": "ok",
            "snapshot_root": str(kwargs["snapshot_root"]),
            "stock_selector_version_id": "selector-v1",
        },
    )

    result = eval_flow_helpers._build_isolated_formal_reference_selector_snapshots(
        snapshot_root=base_root,
        trading_days=["2026-08-25"],
        expected_selector_version="selector-v1",
        selector_replay_identity=frozen_identity if frozen else None,
    )

    expected_root = base_root / fingerprint
    assert captured["snapshot_out_dir"] == expected_root
    assert captured["progress_path"] == expected_root / "progress.json"
    assert captured["replay_request_identity"] == identity
    assert result["snapshot_root"] == str(expected_root)
    assert (base_root / "legacy_snapshot.json").is_file()


def test_rebuilt_formal_reference_selector_root_blocks_non_target_model_path_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected_model_paths = {
        trader: f"/app/models/stock_selection_lgbm_ranker/{trader}.pkl"
        for trader in ("stable", "trend", "opportunistic", "explorer")
    }
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(
        json.dumps(
            {
                "stock_selection_by_trader": {
                    trader: {"diagnostics": {"model_path": model_path}}
                    for trader, model_path in expected_model_paths.items()
                }
            }
        ),
        encoding="utf-8",
    )
    actual_model_paths = {
        **expected_model_paths,
        "trend": "/app/models/stock_selection_lgbm_ranker/trend_stale.pkl",
    }
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_isolated_formal_reference_selector_snapshots",
        lambda **_: {
            "status": "ok",
            "snapshot_root": str((tmp_path / "rebuilt").as_posix()),
            "stock_selector_version_id": "selector-v1",
            "selector_identity_scope": "trader_model_path",
            "stock_selector_model_path": actual_model_paths["explorer"],
            "stock_selector_model_path_by_trader": actual_model_paths,
        },
    )

    result = eval_flow_helpers._resolve_formal_reference_current_selector_snapshot_root(
        runtime_dir=tmp_path,
        formal_candidate_snapshot_binding={
            "status": "required",
            "candidate_snapshot_path": str(candidate_path.as_posix()),
            "expected_stock_selector_version_id": "selector-v1",
            "source_snapshot_root": str((tmp_path / "missing").as_posix()),
        },
        trading_days=["2026-07-31"],
        isolated_snapshot_root=tmp_path / "rebuilt",
        trader_type="explorer",
    )

    assert result["status"] == "blocked"
    assert result["reason"] == "formal_reference_selector_model_path_mismatch_by_trader"
    assert result["mismatches_by_trader"] == {
        "trend": {
            "expected_stock_selector_model_path": expected_model_paths["trend"],
            "actual_stock_selector_model_path": actual_model_paths["trend"],
        }
    }


@pytest.mark.parametrize("frozen_state", ["ready", "missing", "malformed"])
@pytest.mark.parametrize("paired", [False, True])
def test_formal_reference_sidecar_retry_reuses_its_frozen_incumbent_registry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, frozen_state: str, paired: bool,
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    request_kind = "policy_raw_compare" if paired else "formal_reference_eval"
    sidecar_dir = run_dir / request_kind
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = run_dir / "manifest.json"
    manifest_path.write_text("{}", encoding="utf-8")
    current_registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_newer",
                "run_id": f"{trader}_newer_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "newer"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    frozen_registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_frozen",
                "run_id": f"{trader}_frozen_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "frozen"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(current_registry, ensure_ascii=False), encoding="utf-8"
    )
    frozen_path = sidecar_dir / "incumbent_trader_rl_serving_registry_override.json"
    request_path = sidecar_dir / f"{request_kind}_request.json"
    request_bytes = json.dumps({
        "incumbent_trader_rl_serving_registry_override_path": frozen_path.as_posix(),
        "incumbent_artifact_id": "opportunistic_frozen",
    }).encode("utf-8")
    request_path.write_bytes(request_bytes)
    if frozen_state == "ready":
        frozen_path.write_text(json.dumps(frozen_registry), encoding="utf-8")
    elif frozen_state == "malformed":
        frozen_path.write_text("{", encoding="utf-8")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_frozen_20260720",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_account_seed_root", lambda **_: "")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {"account_snapshot_root": "runtime_data/research_accounts/demo"},
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    build_request = (
        _build_policy_raw_compare_sidecar_contract if paired
        else _build_formal_reference_eval_sidecar_contract
    )
    result = build_request(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="opportunistic",
        as_of_date="2026-06-22",
        artifact_id="opportunistic_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
    )

    if frozen_state != "ready":
        assert result["status"] == "blocked"
        assert result["reason"] == "formal_reference_frozen_incumbent_registry_unavailable"
        assert request_path.read_bytes() == request_bytes
        if frozen_state == "missing":
            assert not frozen_path.exists()
        else:
            assert frozen_path.read_text(encoding="utf-8") == "{"
        return
    incumbent = json.loads(
        Path(str(result["incumbent_current_incumbents_snapshot_path"])).read_text(encoding="utf-8")
    )
    assert incumbent["rl_incumbents"]["by_trader"]["opportunistic"]["artifact_id"] == (
        "opportunistic_frozen"
    )


@pytest.mark.parametrize("resume_oos", [False, True])
@pytest.mark.parametrize("compact_evaluation_end", [False, True])
def test_formal_reference_sidecar_preserves_artifact_date_on_newer_eval_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, resume_oos: bool, compact_evaluation_end: bool,
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.setattr(
        eval_flow_helpers, "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    manifest_path = run_dir / "manifest.json"
    training_date = "2026-06-01" if resume_oos else "2026-07-31"
    manifest_path.write_text(
        json.dumps({"as_of_date": training_date}),
        encoding="utf-8",
    )
    registry = {
        "incumbents": {
            trader: {
                "artifact_id": f"{trader}_incumbent",
                "run_id": f"{trader}_run",
                "manifest_path": str(manifest_path),
                "signature": {"version": "v11"},
            }
            for trader in ("stable", "trend", "opportunistic", "explorer")
        }
    }
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(registry), encoding="utf-8"
    )
    frozen_registry = json.loads(json.dumps(registry))
    frozen_registry["incumbents"]["trend"]["artifact_id"] = "trend_frozen_for_batch"
    frozen_registry_path = runtime_dir / "frozen_batch_registry.json"
    frozen_registry_path.write_text(json.dumps(frozen_registry), encoding="utf-8")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_current_selector_snapshot_root",
        lambda **_: {
            "status": "ok",
            "snapshot_root": "runtime_data/research/frozen_selector",
            "stock_selector_version_id": "selector_20260803",
        },
    )
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_account_seed_root", lambda **_: "")
    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_run_isolated_formal_reference_account",
        lambda **_: {"account_snapshot_root": "runtime_data/research_accounts/demo"},
    )
    monkeypatch.setattr(eval_flow_helpers, "_account_snapshot_root_has_days", lambda **_: True)

    sidecar_dir = run_dir / "policy_raw_compare" / "recheck_20260803"
    risk_snapshot = _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"]
    sidecar_dir.mkdir(parents=True)
    local_frozen_registry = sidecar_dir / "incumbent_trader_rl_serving_registry_override.json"
    local_frozen_registry.write_text(json.dumps(frozen_registry), encoding="utf-8")
    request_file = sidecar_dir / "policy_raw_compare_request.json"
    request_file.write_text(json.dumps({
        "incumbent_trader_rl_serving_registry_override_path": local_frozen_registry.as_posix(),
        "evaluation_risk_config_snapshot": risk_snapshot,
    }), encoding="utf-8")
    original_write = eval_flow_helpers._write_json
    persisted_risk_inputs = []

    def check_every_request_write(path, payload):
        if path == request_file:
            from zinfra.utils.process_lock import try_acquire_process_lock

            probe = try_acquire_process_lock(path=str(path.with_suffix(".risk.lock")))
            if probe is not None:
                probe.release()
            assert probe is None
            persisted_risk_inputs.append(payload.get("evaluation_risk_config_snapshot"))
            assert payload.get("evaluation_risk_config_snapshot") == risk_snapshot
            assert payload.get("sector_calibration") == _paired_sector_calibration_identity()
            assert payload.get("bound_market_env") == _paired_bound_market_env_identity()
        return original_write(path, payload)

    monkeypatch.setattr(eval_flow_helpers, "_write_json", check_every_request_write)
    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date=training_date if resume_oos else "2026-08-03",
        evaluation_end_date=("20260803" if compact_evaluation_end else "2026-08-03") if resume_oos else "",
        artifact_id="trend_candidate",
        challenger_compare_summary={},
        challenger_compare_score=0.0,
        promotion_decision={},
        compatibility_signature={"observation": "v11"},
        selection_as_of_date="2026-08-03",
        fair25d_trading_days=_fair25_days("2026-08-03"),
        selection_identity={
            "candidate_snapshot_kind": "selector_snapshot",
            "candidate_snapshot_as_of_date": "2026-08-03",
            "fine_symbols_hash": "fine-demo",
            "observation_schema_version": "obs-v11",
        },
        frozen_incumbent_registry_path=str(frozen_registry_path),
        sidecar_dir_override=sidecar_dir,
        frozen_sector_calibration=_paired_sector_calibration_identity(),
        relative_cross_seed_prior={"policy_raw_compare": {
            "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
            "policy_raw_execution_evidence": {
                "actual_execution_alignment": {
                    "status": "ok",
                    "checked_execution_day_count": 25,
                    "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                },
            },
            "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
            "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-08-03"),
            "compare_window_start": _fair25_days("2026-08-03")[0], "compare_window_end": "2026-08-03",
        }},
    )

    request = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert len(persisted_risk_inputs) == 2
    assert request["evaluation_risk_config_snapshot"] == risk_snapshot
    assert Path(str(result["request_path"])).parent == sidecar_dir
    assert request["request_kind"] == "paired_policy_raw"
    assert request["trader_types"] == ["stable", "trend", "opportunistic", "explorer"]
    assert request["runtime_channel"].startswith("research_recheck_trend_")
    assert request["incumbent_runtime_channel"] == f"{request['runtime_channel']}_incumbent"
    assert request["selection_identity"] == {
        "candidate_snapshot_kind": "selector_snapshot",
        "candidate_snapshot_as_of_date": "2026-08-03",
        "fine_symbols_hash": "fine-demo",
        "observation_schema_version": "obs-v11",
    }
    override = json.loads(
        Path(str(request["trader_rl_serving_registry_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    snapshot = json.loads(
        Path(str(request["current_incumbents_snapshot_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    assert request["as_of_date"] == "2026-08-03"
    assert request["artifact_as_of_date"] == training_date
    assert override["incumbents"]["trend"]["as_of_date"] == training_date
    assert snapshot["rl_incumbents"]["by_trader"]["trend"]["as_of_date"] == training_date
    if resume_oos:
        assert request["training_as_of_date"] == training_date
        assert request["evaluation_end_date"] == "2026-08-03"
        assert request["promotion_metric_scope"] == "post_training_oos"
        assert request["evaluation_trading_days"] == _fair25_days("2026-08-03")
    incumbent_override = json.loads(
        Path(str(request["incumbent_trader_rl_serving_registry_override_path"])).read_text(
            encoding="utf-8"
        )
    )
    assert incumbent_override["incumbents"]["trend"]["artifact_id"] == "trend_frozen_for_batch"


@pytest.mark.parametrize("use_real_builder", [False, True])
@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.parametrize("tamper", ["", "generated_plan_root_base", "incumbent_trajectory_output_dir", "selection_identity", "refresh_derived", "runtime_channel", "frozen_incumbent", "prior_missing_receipt", "prior_old_receipt", "evaluation_risk_config_snapshot", "evaluation_policy_config_snapshot"])
def test_policy_raw_oos_recheck_adapter_separates_training_cutoff_and_forces_research_account(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool, tamper: str, use_real_builder: bool,
) -> None:
    from argparse import Namespace

    from tools.run_rl_training_from_schedule import _build_trader_plan_context

    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    frozen_path = run_dir / "frozen_incumbents.json"
    frozen_registry = {"incumbents": {seat: {"artifact_id": f"{seat}_old"}
                                    for seat in ("stable", "trend", "opportunistic", "explorer")}}
    frozen_path.write_text(json.dumps(frozen_registry), encoding="utf-8")
    candidate_path = tmp_path / "runtime_data" / "candidate_history" / "2026-08-12_candidate_symbols_by_trader.json"
    candidate_path.parent.mkdir(parents=True)
    candidate_path.write_text(json.dumps({"request": {"stock_selector_version_id": "selector_v1"}}), encoding="utf-8")
    formal_meta, _, _ = _build_trader_plan_context(
        trader_type="trend", cfg={"formal_repeat_runs": 2},
        args=Namespace(device="cpu", seed=42, observation_schema_version="",
                       observation_profile="", force_disable_fundamental=False),
        mode="formal", batch_id="producer", as_of_date="2026-08-12",
        reuse_selection_map={}, compare_baseline_map={},
    )
    assert formal_meta["formal_candidate_snapshot_binding"]["source_snapshot_root"] == (
        "runtime_data/stock_selection_history"
    )
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {
                    "frozen_incumbent_registry_path": str(frozen_path),
                    "trader_type": "trend",
                    "as_of_date": "2026-08-12",
                    "model_compatibility_signature": {"observation_schema_version": "v11"},
                    "formal_candidate_snapshot_binding": formal_meta["formal_candidate_snapshot_binding"],
                    "selector_replay_identity": {
                        "status": "ready",
                        "selector_version_id": "selector_v1",
                        "selector_config": {"version_id": "selector_v1"},
                        "selector_config_digest": "selector-config-digest",
                        "candidate_generation_version_id": "candidate_v1",
                        "candidate_generation_config": {"config_version_id": "candidate_v1"},
                        "candidate_generation_config_digest": "candidate-config-digest",
                        "model_content_identities_by_trader": {
                            "stable": {"sha256": "stable"},
                            "trend": {"sha256": "trend"},
                            "opportunistic": {"sha256": "opportunistic"},
                            "explorer": {"sha256": "explorer"},
                        },
                        "selector_manifest_content_identity": {"sha256": "manifest"},
                    },
                    "compare_summary": {},
                    "promotion_decision": {},
                    "compare_config_effective": {"min_improvement_threshold": 0.004},
                    "formal_repeat_promotion_final": True,
                    "schedule_mode": "formal",
                    "training_release_lane": "formal_challenger",
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "research_only": False,
                    "diagnostic_only": False,
                    "registry_write_applied": False,
                    "relative_cross_seed_prior": {"policy_raw_compare": {
                        "status": "ready", "promotion_metric_scope": "overlap_diagnostic",
                        "compare_window_start": "2026-07-20", "compare_window_end": "2026-08-12",
                        **({"evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-08-12")}
                           if tamper == "prior_old_receipt" else {}),
                    }},
                },
            }
        ),
        encoding="utf-8",
    )
    source_manifest_bytes = (run_dir / "manifest.json").read_bytes()
    frozen_registry_bytes = frozen_path.read_bytes()
    captured: dict[str, object] = {}
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )
    def _fake_builder(**kwargs: object) -> dict[str, object]:
        captured.update(kwargs)
        assert not kwargs.get("relative_cross_seed_prior")
        sidecar = Path(str(kwargs["sidecar_dir_override"]))
        sidecar.mkdir(parents=True, exist_ok=True)
        request_path = sidecar / "policy_raw_compare_request.json"
        request_path.write_text(
            json.dumps(
                {
                    "run_id": kwargs["run_id"],
                    "trader_type": kwargs["trader_type"],
                    "artifact_id": kwargs["artifact_id"],
                    "as_of_date": kwargs["as_of_date"],
                    "artifact_as_of_date": "2026-08-12",
                    "evaluation_window_start": _fair25_days("2026-09-16")[0],
                    "evaluation_window_end": kwargs["as_of_date"],
                    "account_snapshot_root": str(sidecar / "research_accounts" / "cash_200000_test"),
                    "trader_rl_serving_registry_override_path": str(sidecar / "trader_registry.json"),
                    "incumbent_trader_rl_serving_registry_override_path": str(sidecar / "incumbent_registry.json"),
                    "current_incumbents_snapshot_override_path": str(sidecar / "challenger_snapshot.json"),
                    "incumbent_current_incumbents_snapshot_override_path": str(sidecar / "incumbent_snapshot.json"),
                    "generated_plan_root_base": str(sidecar / "generated_plans" / "challenger"),
                    "incumbent_generated_plan_root_base": str(sidecar / "generated_plans" / "incumbent"),
                    "trajectory_output_dir": str(sidecar / "trajectories" / "challenger"),
                    "incumbent_trajectory_output_dir": str(sidecar / "trajectories" / "incumbent"),
                    "evaluation_trading_days": kwargs["fair25d_trading_days"],
                    "replay_trading_days": _fair_replay_days("2026-09-16"),
                    "selection_identity": kwargs["selection_identity"],
                    "evaluation_target_source": "policy_raw_seat_local",
                    "evaluation_seat_allocation_mode": "equal_seat",
                    "alignment_mode": "formal-current",
                    "replay_mode": "rebuild_all_with_current_incumbents",
                    "horizons": [25],
                    "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                    "refresh_derived": False, "dry_run": False, "prepare_only": False, "write_reports": True,
                    "runtime_channel": "research_recheck_test", "incumbent_runtime_channel": "research_recheck_test_incumbent",
                    "notes": [],
                }
            ),
            encoding="utf-8",
        )
        (sidecar / "incumbent_registry.json").write_text(json.dumps(frozen_registry), encoding="utf-8")
        return {"status": "planned", "request_path": str(request_path)}

    if use_real_builder:
        # Keep both request builders and the research account producer real.
        # Only the market calendar and selector replay boundary are synthetic.
        monkeypatch.setattr(
            eval_flow_helpers, "_resolve_formal_reference_current_selector_snapshot_root",
            lambda **_: {"status": "ok", "snapshot_root": str(tmp_path / "frozen_selector"),
                         "stock_selector_version_id": "selector_v1"},
        )
        monkeypatch.setattr(
            eval_flow_helpers, "generate_production_aligned_replay_report",
            lambda **_: pytest.fail("request preparation must not execute replay"),
        )
    else:
        monkeypatch.setattr(eval_flow_helpers, "_build_policy_raw_compare_sidecar_contract", _fake_builder)
    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_replay_trading_days",
                        lambda **kwargs: _fair_replay_days("2026-09-16"))
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
        dry_run=dry_run,
    )

    if dry_run:
        assert result["status"] == "preflight_ready"
        assert not captured
        assert not (run_dir / "policy_raw_compare").exists()
        return
    assert result["status"] == "planned"
    assert result["promotion_metric_scope"] == "post_training_oos"
    if not use_real_builder:
        assert captured["as_of_date"] == "2026-09-16"
        assert captured["force_isolated_research_account"] is True
    request = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert isinstance(request, dict)
    assert request["as_of_date"] == "2026-09-16"
    assert request["artifact_as_of_date"] == "2026-08-12"
    assert request["training_as_of_date"] == "2026-08-12"
    assert request["evaluation_end_date"] == "2026-09-16"
    assert request["promotion_metric_scope"] == "post_training_oos"
    assert "strict_post_training_oos_only" in request["notes"]
    request_path = Path(str(result["request_path"]))
    if use_real_builder:
        account_root = Path(str(request["account_snapshot_root"]))
        account_root.relative_to(request_path.parent / "research_accounts")
        snapshots = sorted((account_root / "account_snapshot_history").glob("*.json"))
        assert [path.name for path in snapshots] == [
            f"{day}_account_snapshot.json" for day in _fair_replay_days("2026-09-16")
        ]
        for path in snapshots:
            snapshot = json.loads(path.read_text(encoding="utf-8"))
            assert isinstance(snapshot, dict)
            assert snapshot["cash"] == 200000.0
            assert snapshot["positions"] == {}
            seats = snapshot.get("seats")
            assert isinstance(seats, dict)
            assert set(seats) == {"stable", "trend", "opportunistic", "explorer"}
            for seat in seats.values():
                assert isinstance(seat, dict)
                assert seat == {"cash": 50000.0, "positions": {}}
        guard = _validate_policy_raw_candidate_manifest_ready(
            request_payload=request, trader_type="trend", artifact_id="trend_candidate",
        )
        assert guard["status"] == "ready"
    assert (run_dir / "manifest.json").read_bytes() == source_manifest_bytes
    assert frozen_path.read_bytes() == frozen_registry_bytes
    if tamper == "frozen_incumbent":
        Path(str(request["incumbent_trader_rl_serving_registry_override_path"])).write_text("{}", encoding="utf-8")
    elif tamper and not tamper.startswith("prior_"):
        request[tamper] = True if tamper == "refresh_derived" else {} if tamper == "selection_identity" else str(tmp_path / "formal")
        request_path.write_text(json.dumps(request), encoding="utf-8")
    before = {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()}
    again = build_policy_raw_oos_recheck_request(run_dir=run_dir, evaluation_end_date="2026-09-16", dry_run=True)
    assert again["status"] == ("blocked" if tamper and not tamper.startswith("prior_") else "existing")
    assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before


def test_policy_raw_oos_recheck_adapter_rejects_overlap_before_writing(tmp_path: Path) -> None:
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {},
            }
        ),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-08-12",
        fair25d_trading_days=_fair25_days("2026-08-12"),
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "policy_raw_oos_window_not_after_training_cutoff"
    assert not (run_dir / "policy_raw_compare").exists()


def test_policy_raw_oos_recheck_adapter_rejects_non_seed1_formal_run_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )
    run_dir = tmp_path / "runtime_data" / "training_runs" / "repeat_two"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "repeat_two",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {
                    "schedule_mode": "formal",
                    "training_release_lane": "formal_challenger",
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "registry_write_applied": True,
                },
            }
        ),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "policy_raw_oos_requires_completed_formal_seed1"
    assert not (run_dir / "policy_raw_compare").exists()


@pytest.mark.parametrize(
    ("repeat_index", "current_artifact", "snapshot_case"),
    [
        (2, "trend_candidate", "outside_iofast"),
        (2, "trend_old", "outside_iofast"),
        (1, "trend_old", "outside_iofast"),
        (2, "trend_candidate", "missing_day"),
        (2, "trend_candidate", "ready"),
    ],
)
def test_policy_raw_oos_monitor_requires_current_promoted_repeat_two(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    repeat_index: int,
    current_artifact: str,
    snapshot_case: str,
) -> None:
    from config.path_manager import get_path_manager
    from zservices.data.trad_data_snapshot_runtime import SNAPSHOT_GENERATION_MARKER_NAME

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SCHEDULER_EXECUTION_LANE", raising=False)
    if snapshot_case != "outside_iofast":
        monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
        data_root = tmp_path / "market"
        data_root.mkdir()
        monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: data_root)
        (data_root / SNAPSHOT_GENERATION_MARKER_NAME).write_text(json.dumps({
            "schema_version": "trad_data_snapshot_generation_v1",
            "status": "ready",
            "generation_id": "oos-monitor-fixture",
            "required_end_ymd": "20260916",
        }), encoding="utf-8")
        daily_paths = ["raw/stock/stock_daily/daily/20260916_stock_daily.csv"]
        if snapshot_case == "ready":
            daily_paths.append("raw/index/daily/20260916_index_daily.csv")
        for relative_path in daily_paths:
            daily = data_root / relative_path
            daily.parent.mkdir(parents=True)
            daily.write_text("trade_date\n20260916\n", encoding="utf-8")
    monkeypatch.setattr(
        eval_flow_helpers,
        "resolve_policy_raw_sidecar_snapshot_receipt",
        lambda **_: {},
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "resolve_policy_raw_sidecar_risk_snapshot",
        lambda **_: {},
    )
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: [
            (date.fromisoformat(as_of_date) - timedelta(days=offset)).isoformat()
            for offset in range(horizon_days - 1, -1, -1)
        ],
    )
    run_dir = tmp_path / "runtime_data" / "training_runs" / "promoted_run"
    run_dir.mkdir(parents=True)
    frozen_path = run_dir / "frozen_incumbents.json"
    frozen_path.write_text(
        json.dumps({"incumbents": {seat: {"artifact_id": f"{seat}_old"}
                                    for seat in ("stable", "trend", "opportunistic", "explorer")}}),
        encoding="utf-8",
    )
    current_registry = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    current_registry.parent.mkdir(parents=True, exist_ok=True)
    current_registry.write_text(
        json.dumps({"incumbents": {"trend": {"artifact_id": current_artifact}}}),
        encoding="utf-8",
    )
    metadata = {
        "trader_type": "trend",
        "as_of_date": "2026-08-12",
        "schedule_mode": "formal",
        "training_release_lane": "formal_challenger",
        "repeat_index": repeat_index,
        "repeat_total": 2,
        "research_only": False,
        "diagnostic_only": False,
        "registry_write_applied": repeat_index == 2,
        "formal_repeat_promotion_final": repeat_index == 2,
        "frozen_incumbent_registry_path": str(frozen_path),
        "formal_candidate_snapshot_binding": {
            "status": "required",
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-08-12_candidate_symbols_by_trader.json",
            "expected_stock_selector_version_id": "selector_v1",
        },
        "selector_replay_identity": {
            "status": "ready",
            "selector_version_id": "selector_v1",
            "selector_config": {"version_id": "selector_v1"},
            "candidate_generation_config": {"version_id": "candidate_v1"},
            "selector_manifest_content_identity": {"sha256": "manifest"},
            "model_content_identities_by_trader": {
                seat: {"sha256": seat} for seat in ("stable", "trend", "opportunistic", "explorer")
            },
        },
    }
    (run_dir / "manifest.json").write_text(
        json.dumps({
            "status": "completed",
            "run_id": "promoted_run",
            "trader_type": "trend",
            "as_of_date": "2026-08-12",
            "stages": {"artifact": {"artifact_id": "trend_candidate"}},
            "metadata": metadata,
        }),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
        dry_run=True,
        monitoring_only=True,
    )
    if snapshot_case == "missing_day":
        assert result["status"] == "blocked"
        assert result["reason"] == "policy_raw_snapshot_generation_coverage_missing"
    elif repeat_index == 2 and current_artifact == "trend_candidate":
        assert result["status"] == "preflight_ready"
    else:
        assert result["status"] == "blocked"
        assert result["reason"] == "policy_raw_oos_monitor_requires_current_promoted_repeat2"
    assert not (run_dir / "policy_raw_compare").exists()


def test_policy_raw_oos_recheck_adapter_rejects_missing_selector_identity_before_writing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        eval_flow_helpers,
        "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: _fair25_days(str(as_of_date)),
    )
    run_dir = tmp_path / "runtime_data" / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True)
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "status": "completed",
                "run_id": "demo_run",
                "trader_type": "trend",
                "as_of_date": "2026-08-12",
                "stages": {"artifact": {"artifact_id": "trend_candidate"}},
                "metadata": {
                    "formal_candidate_snapshot_binding": {
                        "status": "required",
                        "candidate_snapshot_path": "runtime_data/research/candidate.json",
                        "expected_stock_selector_version_id": "selector_v1",
                        "source_snapshot_root": "runtime_data/research/selector_history",
                    },
                    "schedule_mode": "formal",
                    "training_release_lane": "formal_challenger",
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "research_only": False,
                    "diagnostic_only": False,
                    "registry_write_applied": False,
                },
            }
        ),
        encoding="utf-8",
    )
    result = build_policy_raw_oos_recheck_request(
        run_dir=run_dir,
        evaluation_end_date="2026-09-16",
        fair25d_trading_days=_fair25_days("2026-09-16"),
    )
    assert result["status"] == "blocked"
    assert result["reason"] == "policy_raw_oos_selector_replay_identity_missing"
    assert not (run_dir / "policy_raw_compare").exists()


def test_formal_reference_sidecar_contract_reuses_current_fair_account_snapshot_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    account_seed_root = "runtime_data/research_accounts/cash_200000_demo"
    rolling_account_root = "runtime_data/production_aligned_replay_generated_plans/demo/research_accounting"
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **kwargs: {
            "status": "ok",
            "window_end": "2026-06-22",
            "account_snapshot_root": rolling_account_root,
            "account_seed_root": account_seed_root,
        }
        if kwargs.get("evaluation_target_source") == "formal_current"
        else {"status": "rejected"},
    )
    snapshot_dir = runtime_dir / "research_accounts" / "cash_200000_demo" / "account_snapshot_history"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    for day in _fair_replay_days("2026-06-22"):
        (snapshot_dir / f"{day}_account_snapshot.json").write_text("{}", encoding="utf-8")

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="explorer",
        as_of_date="2026-06-22",
        artifact_id="explorer_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-22"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] == "runtime_data/research_accounts/cash_200000_demo"
    assert request_payload["account_snapshot_root"] != rolling_account_root
    assert request_payload["account_snapshot_source"] == "research_current_incumbents_fair25d_reuse"


def test_formal_reference_account_seed_requires_exact_canonical_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_: {
            "status": "ok",
            "window_end": "2026-06-21",
            "account_seed_root": "runtime_data/research_accounts/cash_200000_stale",
        },
    )

    assert (
        eval_flow_helpers._resolve_formal_reference_account_seed_root(
            as_of_date="2026-06-22",
            trader_types=["stable", "trend", "opportunistic", "explorer"],
            trading_days=["2026-06-01"],
        )
        == ""
    )


def test_formal_reference_account_seed_requires_canonical_seed_field(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_: {"status": "ok", "window_end": "2026-06-22"},
    )

    assert eval_flow_helpers._resolve_formal_reference_account_seed_root(
        as_of_date="2026-06-22",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        trading_days=["2026-06-01"],
    ) == ""


def test_formal_reference_sidecar_contract_blocks_selection_date_mismatch(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    (runtime_dir / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                }
            }
        ),
        encoding="utf-8",
    )

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-07-03",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        selection_as_of_date="2026-07-02",
        fair25d_trading_days=_fair25_days("2026-07-03"),
    )

    assert result["status"] == "blocked"
    assert result["reason"] == "selection_as_of_date_mismatch"
    assert result["request_path"] == ""


def test_formal_reference_sidecar_contract_skips_stale_account_snapshot_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    (runtime_dir / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260703_200kacct.json").write_text(
        json.dumps(
            {
                "request": {
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_stale_demo",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_: {"status": "rejected", "reason": "bound_report_missing"},
    )
    snapshot_dir = runtime_dir / "research_accounts" / "cash_200000_stale_demo" / "account_snapshot_history"
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    (snapshot_dir / "2026-06-26_account_snapshot.json").write_text("{}", encoding="utf-8")

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-07-03",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-07-03"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] != "runtime_data/research_accounts/cash_200000_stale_demo"
    assert request_payload["account_snapshot_source"] == "run_isolated_research_200k_generated"


def test_formal_reference_sidecar_contract_reuses_global_fair_account_snapshot_root_for_isolated_trial(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    monkeypatch.chdir(tmp_path)
    global_runtime_dir = tmp_path / "runtime_data"
    trial_runtime_dir = (
        global_runtime_dir
        / "experiments"
        / "optuna"
        / "study_demo"
        / "trial_runtime"
        / "trial_000"
    )
    run_dir = trial_runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    registry_path = trial_runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    report_path = global_runtime_dir / "production_aligned_replay_history__research_current_incumbents_fair25d_20260626" / "report.json"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(
            {
                "status": "ok",
                "results": {
                    "lane_comparability_evidence": {
                        "actual_execution_alignment": {
                            "status": "ok",
                            "execution_identity_scopes": [NAMED_SEAT_EXECUTION_INPUT_IDENTITY_SCOPE_V2],
                        }
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    (
        global_runtime_dir
        / "production_aligned_replay_runtime__research_current_incumbents_fair25d_20260626_200kacct.json"
    ).write_text(
        json.dumps(
            {
                "report_last_path": str(report_path.as_posix()),
                "request": {
                    "account_snapshot_root": "runtime_data/research_accounts/cash_200000_global_demo",
                }
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    snapshot_dir = (
        global_runtime_dir / "research_accounts" / "cash_200000_global_demo" / "account_snapshot_history"
    )
    snapshot_dir.mkdir(parents=True, exist_ok=True)
    for day in _fair_replay_days("2026-06-26"):
        (snapshot_dir / f"{day}_account_snapshot.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service.resolve_current_research_fair25d_evidence",
        lambda **_: {
            "status": "ok",
            "window_end": "2026-06-26",
            "account_seed_root": "runtime_data/research_accounts/cash_200000_global_demo",
        },
    )

    result = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir,
        run_id="demo_run",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_artifact",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )

    request_payload = json.loads(Path(str(result["request_path"])).read_text(encoding="utf-8"))
    assert request_payload["account_snapshot_root"] == "runtime_data/research_accounts/cash_200000_global_demo"


def test_formal_reference_sidecar_contract_runtime_channel_is_unique_per_run_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _patch_formal_reference_preroll(monkeypatch)
    runtime_dir = tmp_path / "runtime_data"
    run_dir_a = runtime_dir / "training_runs" / "rl_trend_20260701_093615_44727"
    run_dir_b = runtime_dir / "training_runs" / "rl_trend_20260701_123425_44727"
    run_dir_a.mkdir(parents=True, exist_ok=True)
    run_dir_b.mkdir(parents=True, exist_ok=True)
    registry_path = runtime_dir / "trader_rl_incumbent_registry.json"
    registry_path.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "incumbents": {
                    "stable": {"artifact_id": "stable_old"},
                    "trend": {"artifact_id": "trend_old"},
                    "opportunistic": {"artifact_id": "opp_old"},
                    "explorer": {"artifact_id": "explorer_old"},
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    result_a = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir_a,
        run_id="rl_trend_20260701_093615_44727",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_a",
        challenger_compare_summary={"profitability_after_fee": 0.1},
        challenger_compare_score=0.9,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )
    result_b = _build_formal_reference_eval_sidecar_contract(
        run_dir=run_dir_b,
        run_id="rl_trend_20260701_123425_44727",
        trader_type="trend",
        as_of_date="2026-06-26",
        artifact_id="trend_candidate_b",
        challenger_compare_summary={"profitability_after_fee": 0.11},
        challenger_compare_score=0.91,
        promotion_decision={"decision": "keep_incumbent"},
        compatibility_signature={"observation": "v1"},
        fair25d_trading_days=_fair25_days("2026-06-26"),
    )

    assert result_a["runtime_channel"] != result_b["runtime_channel"]
    request_payload = json.loads(
        (run_dir_a / "formal_reference_eval" / "formal_reference_eval_request.json").read_text(
            encoding="utf-8"
        )
    )
    assert request_payload["evaluation_seat_allocation_mode"] == "equal_seat"
    assert len(str(request_payload["runtime_channel"])) <= 64
    assert len(str(request_payload["incumbent_runtime_channel"])) <= 64
    assert (
        str(request_payload["runtime_channel"])[:64]
        != str(request_payload["incumbent_runtime_channel"])[:64]
    )


@pytest.mark.parametrize("future_sector_fit", [False, True])
def test_execute_formal_reference_eval_sidecar_returns_compare_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, future_sector_fit: bool,
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history = runtime_dir / "trading_plan_offline_eval_history" / "demo.json"
    offline_eval_history.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history.write_text(
        json.dumps(
            {
                "inputs": {"artifact_identity": "research_formal_current_protected"},
                "window_end": "2026-06-22",
                "explorer__25": {
                    "window_start": _fair25_days("2026-06-22")[0],
                    "window_end": "2026-06-22",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {"status": "ok"},
                    "candidate": {
                        "replay_mode": "formal_current_order_based_v1",
                        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                        "metrics": {
                            "total_return": 0.12,
                            "max_drawdown": -0.05,
                            "win_rate": 0.58,
                            "profit_factor": 1.8,
                            "sharpe_ratio": 1.2,
                            "final_value": 112000.0,
                            "fees_total": 120.0,
                            "trade_count": 7,
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                "as_of_date": "2026-05-18",
                # The fair-window end is not the model training cutoff.  The
                # temporal gate must use this artifact date for PIT qualification.
                "artifact_as_of_date": "2026-05-30",
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "selection_identity": {
                    "candidate_snapshot_kind": "selector_snapshot",
                    "broad_symbols_hash": "broad-fixture",
                    "fine_symbols_hash": "fine-fixture",
                },
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    replay_calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        replay_calls.append(dict(kwargs))
        return {
            "results": {
                "effective_plan_root": "runtime_data/generated/demo/abc",
                "replay_window_coverage_facts": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "offline_eval_replay": {
                    "items": [
                        {
                            "artifacts": {
                                "research_snapshot": str(offline_eval_history.as_posix()),
                            }
                        }
                    ]
                },
            }
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_rolling_research_account_evidence",
        lambda **_kwargs: _continuous_account_evidence(),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    if future_sector_fit:
        manifest_path = tmp_path / "future_fit_manifest.json"
        manifest_path.write_text(json.dumps({"metadata": {
            "enable_sector_features": True,
            "sector_features": {"calibration": {
                "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
                "ready": True, "model_version_id": "sector-future-fit", "artifact_path": "sector-future-fit/manifest.json",
                "data_start_date": "2026-01-01", "data_end_date": "2026-06-01",
                "created_at_utc": "2026-06-23T00:00:00Z",
                "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
            }},
        }}))
        registry = tmp_path / "future_fit_registry.json"
        registry.write_text(json.dumps({"incumbents": {"explorer": {"manifest_path": str(manifest_path)}}}))
        payload = json.loads(request_path.read_text())
        payload["trader_rl_serving_registry_override_path"] = str(registry)
        # The price window is strictly OOS; only the calibration has future fit data.
        payload["artifact_as_of_date"] = "2026-05-28"
        request_path.write_text(json.dumps(payload))

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="explorer",
        artifact_id="candidate_artifact",
    )

    assert result["status"] == "executed"
    compare_summary = _require_mapping(result["compare_summary"])
    assert compare_summary["status"] == "degraded"
    fairness = _require_mapping(result["replay_window_coverage_facts"])
    if future_sector_fit:
        assert fairness["temporal_oos_status"] == "unavailable"
        assert fairness["temporal_oos_qualification"]["reason"] == "sector_calibration_fit_after_training_cutoff"
        assert fairness["can_be_used_for_replace_decision"] is False
        assert fairness["temporal_oos_qualification"]["challenger_training_as_of_date"] == "2026-05-28"
    else:
        assert fairness["temporal_oos_status"] == "research_current_overlap"
        assert fairness["temporal_oos_qualification"]["challenger_training_as_of_date"] == "2026-05-30"
    assert compare_summary["profitability_after_fee"] == 0.12
    assert "rolling_20d_profitability_after_fee_p50" not in compare_summary
    assert compare_summary["quality_gate_passed"] is False
    assert replay_calls[0]["trajectory_output_dir"] == str(
        (request_path.parent / "trajectories" / "challenger").as_posix()
    )
    assert replay_calls[0]["use_resume"] is True
    assert replay_calls[0]["selection_identity"] == {
        "candidate_snapshot_kind": "selector_snapshot",
        "broad_symbols_hash": "broad-fixture",
        "fine_symbols_hash": "fine-fixture",
    }
    result_path = request_path.parent / "formal_reference_eval_result.json"
    result_payload = json.loads(result_path.read_text(encoding="utf-8"))
    assert result_payload["status"] == "executed"
    assert result_payload["request_sha256"]
    assert result_payload["compare_summary"]["profitability_after_fee"] == 0.12


@pytest.mark.parametrize(("execution_lane", "binding", "execution_evidence"), [
    *[(lane, binding, "normal") for lane in ("research_iofast", "scheduler") for binding in ("distinct", "shared", "missing")],
    *[("research_iofast", "distinct", case) for case in ("snapshot_missing_end_index", "snapshot_empty_end_index")],
    *[("scheduler", "distinct", case) for case in (
        "missing", "bad_hash", "both_bad_hash", "daily", "limit", "suspend", "calendar", "fee",
        "actual_incomplete", "actual_short", "risk_missing", "risk_changed", "policy_missing", "policy_changed",
        "market_missing", "market_changed", "sector_missing", "sector_changed",
    )],
    *[("research_iofast", "distinct", case) for case in ("receipt_missing", "receipt_different", "receipt_bad_hash", "receipt_both_missing")],
    *[("research_iofast", "distinct", case) for case in ("pit_available_before_plan", "pit_late")],
    ("research_iofast", "distinct", "cost_frozen"),
    ("research_iofast", "distinct", "challenger_scorecard_commission_drift"),
    ("research_iofast", "distinct", "challenger_scorecard_cost_missing"),
    ("research_iofast", "distinct", "incumbent_scorecard_model_drift"),
])
def test_execute_formal_reference_eval_sidecar_returns_paired_incumbent_candidate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, execution_lane: str, binding: str, execution_evidence: str,
) -> None:
    import zservices.data.trad_data_snapshot_runtime as snapshot_runtime
    from zservices.sector.sector_feature_provider import load_sector_env_calibration_snapshot

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", execution_lane)
    from config.path_manager import get_path_manager

    monkeypatch.setenv("TRAD_DATA_DIR", str(tmp_path / "trad_data"))
    unified_root = get_path_manager().get_data_dir()
    missing_end_index = execution_evidence == "snapshot_missing_end_index"
    empty_end_index = execution_evidence == "snapshot_empty_end_index"
    (unified_root / snapshot_runtime.SNAPSHOT_GENERATION_MARKER_NAME).write_text(json.dumps({
        "schema_version": "trad_data_snapshot_generation_v1", "status": "ready", "generation_id": "pair_fixture",
        "required_end_ymd": "20260623" if missing_end_index or empty_end_index else "20260622",
    }), encoding="utf-8")
    stock_dir = unified_root / "raw/stock/stock_daily/daily"
    index_dir = unified_root / "raw/index/daily"
    stock_dir.mkdir(parents=True)
    index_dir.mkdir(parents=True)
    (stock_dir / "20260622_stock_daily.csv").write_text("trade_date\n20260622\n", encoding="utf-8")
    if not missing_end_index:
        (index_dir / "20260622_index_daily.csv").write_text(
            "" if empty_end_index else "trade_date\n20260622\n", encoding="utf-8",
        )
    if missing_end_index or empty_end_index:
        (stock_dir / "20260623_stock_daily.csv").write_text("trade_date\n20260623\n", encoding="utf-8")
        (index_dir / "20260623_index_daily.csv").write_text("trade_date\n20260623\n", encoding="utf-8")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(tmp_path / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "readers")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_STATUS_LAST_PATH", tmp_path / "status.json")
    monkeypatch.setattr(
        snapshot_runtime,
        "build_snapshot_status",
        lambda **_kwargs: {"host_ready": True, "snapshot_ready": False, "status": "stale"},
    )
    refresh_calls: list[bool] = []

    def refresh(**_kwargs: object) -> dict[str, object]:
        refresh_calls.append(True)
        return {"status": "isolated_refresh_allowed"}

    monkeypatch.setattr(snapshot_runtime, "refresh_unified_snapshot", refresh)

    def check_refresh() -> None:
        refreshed = snapshot_runtime.ensure_snapshot_ready(
            required_end_date="2026-06-22", refresh_reason="isolated_pair_gap",
            host_root=tmp_path / "host", snapshot_root=tmp_path / "snapshot", force_refresh=True,
        )
        assert refreshed["status"] == (
            "snapshot_in_use" if execution_lane == "research_iofast" else "isolated_refresh_allowed"
        )

    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    sidecar_dir = run_dir / "formal_reference_eval"
    sidecar_dir.mkdir(parents=True, exist_ok=True)
    calibration_path = runtime_dir / "sector_env_model_last.json"
    calibration_path.write_text(json.dumps({"calibration": {"heat_strength_high": 0.2, "heat_strength_low": -0.2}}))
    request_path = sidecar_dir / "formal_reference_eval_request.json"
    incumbent_registry_path = sidecar_dir / "incumbent_registry.json"
    challenger_registry_path = sidecar_dir / "challenger_registry.json"
    incumbent_registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "incumbent_artifact",
                        "manifest_path": str((sidecar_dir / "incumbent_manifest.json").as_posix()),
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    challenger_manifest_path = run_dir / "manifest.json"
    challenger_manifest_path.write_text(
        json.dumps(
            {
                "status": "completed",
                "stages": {"artifact": {"artifact_id": "challenger_artifact"}},
            }
        ),
        encoding="utf-8",
    )
    challenger_registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "trend": {
                        "artifact_id": "challenger_artifact",
                        "manifest_path": str(challenger_manifest_path.as_posix()),
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    from zservices.market_env import daily_facts_runtime as facts

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", sidecar_dir)
    challenger_version = "incumbent_version" if binding == "shared" else "challenger_version"
    versions = ["incumbent_version", challenger_version]
    from zservices.trading.production_aligned_replay_service import _load_replay_generation_base_config

    replay_days = _fair_replay_days("2026-06-22")
    scorecard_case = execution_evidence if "_scorecard_" in execution_evidence else ""
    use_cost_snapshot = bool(scorecard_case) or execution_evidence in {"cost_frozen", "pit_available_before_plan", "pit_late"}
    frozen_cost = {"commission": 0.0003, "slippage": 0.001, "model_id": "fixture_cost_v1"}
    if execution_evidence == "cost_frozen" or scorecard_case:
        execution_evidence = "normal"
    pit_case = execution_evidence if execution_evidence in {"pit_available_before_plan", "pit_late"} else ""
    sector_archive: Path | None = None
    expected_sector_input: dict[str, object] = {
        "trend": {"binding_version": "legacy_runtime_snapshot", "heat_strength_high": 0.2, "heat_strength_low": -0.2},
    }
    if pit_case:
        from zservices.jobs.data_update_scheduler import defaults as scheduler_defaults

        execution_evidence = "normal"
        first_plan_day = date.fromisoformat(replay_days[0])
        fit_day = first_plan_day - timedelta(days=3)
        late_fit_day = date.fromisoformat(replay_days[1]) + timedelta(days=1)
        sector_version = f"sector_env_calibration_{fit_day:%Y%m%d}_000000"
        created_at = f"{fit_day}T00:00:00+00:00"
        published_at = f"{fit_day}T01:00:00+00:00"
        calibration = {"heat_strength_high": 0.2, "heat_strength_low": -0.2}
        receipt_root = tmp_path / "task_history"
        receipt_root.mkdir()
        monkeypatch.setattr(scheduler_defaults, "resolve_history_dir", lambda: str(receipt_root))
        sector_archive = Path("runtime_data") / "sector_env_training_runs" / sector_version / "manifest.json"
        sector_archive.parent.mkdir(parents=True)
        sector_archive.write_text(json.dumps({
            "job_id": sector_version, "status": "completed", "created_at_utc": created_at,
            "data_end_date": fit_day.isoformat(), "calibration": calibration,
            "metadata": {"data_update_task_id": "fixture_sector_task"},
        }), encoding="utf-8")
        (Path("runtime_data") / "sector_env_training_history.json").write_text(json.dumps([
            {"model_version_id": sector_version, "created_at_utc": created_at},
        ]), encoding="utf-8")
        (receipt_root / "fixture_sector_task.json").write_text(json.dumps({
            "status": "completed", "completed_at": published_at,
            "metadata": {"market_env_training": {
                "success": True, "model_version_id": sector_version, "calibration": calibration,
                "artifact_path": sector_archive.as_posix(),
            }},
        }), encoding="utf-8")
        sector_identity = {
            "model_version_id": sector_version, "manifest_sha256": hashlib.sha256(sector_archive.read_bytes()).hexdigest(),
            "fit_end": fit_day.isoformat(), "published_at": published_at, **calibration,
        }
        expected_sector_input = {
            "trend": {"binding_version": "legacy_runtime_plan_date_v1", "by_plan_date": dict.fromkeys(replay_days, sector_identity)},
        }

        def model_context(model_version_id: str) -> dict[str, str]:
            model_fit_day = late_fit_day if pit_case == "pit_late" and model_version_id == challenger_version else fit_day
            created_day = model_fit_day + timedelta(days=1)
            return {
                "status": "ready",
                "model_training_sample_end_date": model_fit_day.isoformat(),
                "model_created_at": f"{created_day.isoformat()}T08:00:00+08:00",
            }

        monkeypatch.setattr(facts, "resolve_market_env_model_context", model_context)
    lookback_days = _load_replay_generation_base_config().candidate_ohlcv_lookback_days
    facts_start = date.fromisoformat(replay_days[0]) - timedelta(
        days=lookback_days + max(90, 20 * 2)
    )
    # The pair freezes the complete serving input range before either replay.
    # Use the same isolated open-day calendar for facts and coverage validation.
    facts_days = _market_env_calendar_days(tmp_path, monkeypatch, str(facts_start), replay_days[-1])
    _write_paired_raw_index(tmp_path, monkeypatch, facts_days)
    assert facts._validate_market_env_trade_date_coverage(
        facts_days,
        required_start_date=str(facts_start),
        required_end_date=str(replay_days[-1]),
    )["status"] == "ready"
    for manifest_file, version in ((sidecar_dir / "incumbent_manifest.json", versions[0]), (challenger_manifest_path, versions[1])):
        manifest_payload = json.loads(manifest_file.read_text()) if manifest_file.exists() else {}
        manifest_payload["metadata"] = {
            "enable_sector_features": True,
            "enable_market_env_features": True,
            "market_env_model_version_id": f" {version} ",
            "market_env_features": {"index_symbol": " 000001.SH ", "lookback_days": 20},
            "observation_contract": {"feature_count": 485, "enable_market_env_features": True, "enable_sector_features": True},
        }
        manifest_file.write_text(json.dumps(manifest_payload), encoding="utf-8")
        pd.DataFrame({
            "trade_date": facts_days, "market_env_model_version_id": version,
            "market_env_probability_distribution_json": json.dumps({"trend_up": 0.5, "trend_down": 0.5}),
        }).to_csv(sidecar_dir / f"market_env_daily_facts__000001.SH__{version}.csv", index=False)

    if binding == "missing":
        (sidecar_dir / f"market_env_daily_facts__000001.SH__{challenger_version}.csv").unlink()
    disk_reads: list[Path] = []
    original_load = facts._load_daily_facts_csv

    def counted_load(path: Path, *, deduplicate: bool = True) -> pd.DataFrame:
        disk_reads.append(path)
        return original_load(path, deduplicate=deduplicate)

    monkeypatch.setattr(facts, "_load_daily_facts_csv", counted_load)

    def _write_eval(path: Path, *, total_return: float) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        scorecard_config = {
            "commission": frozen_cost["commission"],
            "slippage": frozen_cost["slippage"],
            "cost_model_id": frozen_cost["model_id"],
        }
        if scorecard_case == "challenger_scorecard_commission_drift" and path.name == "challenger.json":
            scorecard_config["commission"] = 0.0
        elif scorecard_case == "incumbent_scorecard_model_drift" and path.name == "incumbent.json":
            scorecard_config["cost_model_id"] = "other_cost"
        elif scorecard_case == "challenger_scorecard_cost_missing" and path.name == "challenger.json":
            scorecard_config.clear()
        path.write_text(
            json.dumps(
                {
                    "inputs": {"artifact_identity": "research_policy_raw_protected"},
                    **({"config": scorecard_config} if scorecard_config else {}),
                    "window_end": "2026-06-22",
                    "trend__25": {
                        "window_start": _fair25_days("2026-06-22")[0],
                        "window_end": "2026-06-22",
                        "horizon": 25,
                        "plan_coverage_ratio": 1.0,
                        "effective_25d_evidence": {"status": "ok"},
                        "candidate": {
                            "replay_mode": eval_flow_helpers.POLICY_RAW_ORDER_REPLAY_MODE,
                            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                            "metrics": {
                                "total_return": total_return,
                                "max_drawdown": -0.05,
                                "win_rate": 0.58,
                                "profit_factor": 1.8,
                                "sharpe_ratio": 1.2,
                                "final_value": 200000.0 * (1.0 + total_return),
                                "fees_total": 120.0,
                                "trade_count": 7,
                            },
                        },
                    },
                }
            ),
            encoding="utf-8",
        )

    incumbent_eval_path = runtime_dir / "trading_plan_offline_eval_history" / "incumbent.json"
    challenger_eval_path = runtime_dir / "trading_plan_offline_eval_history" / "challenger.json"
    _write_eval(incumbent_eval_path, total_return=0.05)
    _write_eval(challenger_eval_path, total_return=0.12)
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                **({"promotion_metric_scope": "recent_fair25d"} if pit_case else {}),
                **({"evaluation_cost_model_snapshot": frozen_cost} if use_cost_snapshot else {}),
                "trader_types": ["trend"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "generated_plan_root_base": "runtime_data/generated/challenger",
                "incumbent_generated_plan_root_base": "runtime_data/generated/incumbent",
                "account_snapshot_root": "runtime_data/research_accounts/cash_200000_demo",
                "write_reports": True,
                "runtime_channel": "research_challenger",
                "incumbent_runtime_channel": "research_incumbent",
                "alignment_mode": "formal-current",
                "evaluation_target_source": "policy_raw_seat_local",
                "trader_rl_serving_registry_override_path": str(challenger_registry_path.as_posix()),
                "incumbent_trader_rl_serving_registry_override_path": str(
                    incumbent_registry_path.as_posix()
                ),
            }
        ),
        encoding="utf-8",
    )

    replay_calls: list[dict[str, object]] = []

    def _fake_replay(**kwargs: object) -> dict[str, object]:
        replay_calls.append(dict(kwargs))
        if use_cost_snapshot:
            assert kwargs["evaluation_cost_model_snapshot"] == frozen_cost
        assert len(disk_reads) == len(set(versions))
        from zservices.training.rl_serving_runtime_observation import (
            get_bound_serving_policy_snapshot,
            get_bound_serving_risk_snapshot,
        )

        actual_risk = get_bound_serving_risk_snapshot()
        actual_policy = get_bound_serving_policy_snapshot()
        assert actual_risk == json.loads(request_path.read_text())["evaluation_risk_config_snapshot"]
        assert actual_policy == json.loads(request_path.read_text())["evaluation_policy_config_snapshot"]
        # Both versions must already be captured before the first replay. A
        # producer may now publish different complete files between consumers.
        if len(replay_calls) == 1:
            calibration_path.write_text(json.dumps({"calibration": {"heat_strength_high": 0.8, "heat_strength_low": -0.2}}))
            for version in set(versions):
                path = sidecar_dir / f"market_env_daily_facts__000001.SH__{version}.csv"
                changed = pd.read_csv(path)
                changed["market_env_probability_distribution_json"] = json.dumps({"trend_up": 0.9, "trend_down": 0.1})
                changed.to_csv(path, index=False)
        for version in set(versions):
            loaded, diag = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id=version)
            assert diag["status"] == "ready"
            assert json.loads(loaded.iloc[0]["market_env_probability_distribution_json"])["trend_up"] == 0.5
            loaded.iloc[0, loaded.columns.get_loc("market_env_probability_distribution_json")] = "caller mutation"
        check_refresh()
        assert load_sector_env_calibration_snapshot()["calibration"] == {"heat_strength_high": 0.2, "heat_strength_low": -0.2}
        assert _require_mapping(kwargs["selection_identity"])["sector_calibration"] == expected_sector_input
        if execution_lane == "research_iofast":
            receipt = _require_mapping(_require_mapping(kwargs["selection_identity"])["evaluation_snapshot_input_receipt"])
            assert receipt == json.loads(request_path.read_text())["evaluation_snapshot_input_receipt"]
        if execution_lane == "research_iofast":
            with snapshot_runtime.hold_unified_snapshot_read_lease(purpose="isolated_replay"):
                assert len(snapshot_runtime._active_snapshot_reader_locks()) == 2
            # The inner replay lease has ended; the pair must still prevent refresh.
            check_refresh()
        registry_path = str(kwargs.get("trader_rl_serving_registry_override_path") or "")
        from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_bound_market_env_identity

        bound_identity = build_replay_bound_market_env_identity(
            registry_path=registry_path, trader_types=["trend"], plan_dates=_fair_replay_days("2026-06-22"),
        )
        assert _require_mapping(kwargs["selection_identity"])["bound_market_env"] == bound_identity
        eval_path = incumbent_eval_path if registry_path == str(incumbent_registry_path.as_posix()) else challenger_eval_path
        returned_identity = dict(_require_mapping(kwargs["selection_identity"]))
        is_incumbent = registry_path == str(incumbent_registry_path.as_posix())
        if not is_incumbent and execution_evidence == "market_missing":
            returned_identity.pop("bound_market_env")
        elif not is_incumbent and execution_evidence == "market_changed":
            returned_identity["bound_market_env"] = {"trend": {"enabled": False}}
        elif not is_incumbent and execution_evidence == "sector_missing":
            returned_identity.pop("sector_calibration")
        elif not is_incumbent and execution_evidence == "sector_changed":
            returned_identity["sector_calibration"] = {"trend": {"status": "unused"}}
        actual_execution = _paired_execution_evidence(execution_evidence, incumbent=is_incumbent)
        shared = _require_mapping(actual_execution.get("shared_execution_condition_identity", {}))
        if shared:
            shared["evaluation_risk_config_snapshot"] = actual_risk
            shared["evaluation_policy_config_snapshot"] = actual_policy
            if not is_incumbent and execution_evidence == "policy_missing":
                shared.pop("evaluation_policy_config_snapshot")
            elif not is_incumbent and execution_evidence == "policy_changed":
                changed_policy = json.loads(json.dumps(actual_policy))
                stop_loss = changed_policy["config"].setdefault("stop_loss_policy", {})
                stop_loss["enabled"] = not stop_loss.get("enabled", False)
                changed_policy["config_sha256"] = _execution_condition_digest(changed_policy["config"])
                shared["evaluation_policy_config_snapshot"] = changed_policy
            if not is_incumbent and execution_evidence == "risk_missing":
                shared.pop("evaluation_risk_config_snapshot")
            elif not is_incumbent and execution_evidence == "risk_changed":
                changed_config = dict(actual_risk["config"])
                changed_config["max_position_size"] = 0.1
                shared["evaluation_risk_config_snapshot"] = {"schema_version": 1, "config": changed_config,
                                                           "config_sha256": _execution_condition_digest(changed_config)}
            if execution_evidence not in {"bad_hash", "both_bad_hash"}:
                shared["content_digest"] = _execution_condition_digest({key: value for key, value in shared.items()
                                                                        if key not in {"status", "reasons", "content_digest", "facts_only"}})
            actual_execution["shared_execution_condition_identity"] = shared
        if execution_evidence.startswith("receipt_") and (not is_incumbent or execution_evidence == "receipt_both_missing"):
            if execution_evidence in {"receipt_missing", "receipt_both_missing"}:
                returned_identity.pop("evaluation_snapshot_input_receipt")
            else:
                returned_receipt = dict(_require_mapping(returned_identity["evaluation_snapshot_input_receipt"]))
                if execution_evidence == "receipt_bad_hash":
                    returned_receipt["content_digest"] = "0" * 64
                else:
                    returned_receipt = _snapshot_input_receipt("2026-06-22", generation="next")
                returned_identity["evaluation_snapshot_input_receipt"] = returned_receipt
        return {
            "status": "ok",
            "request": {"selection_identity": returned_identity},
            "results": {
                "effective_plan_root": str(kwargs.get("generated_plan_root_base") or ""),
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "frozen_replay_input_digests": {
                    "selector_snapshot": {
                        "status": "ok",
                        "content_digest": "selector_same",
                    },
                    "account_seed": {
                        "status": "ok",
                        "content_digest": "account_same",
                    },
                },
                "policy_raw_equal_seat_account_contract": {
                    "status": "ok",
                    "contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                },
                "lane_comparability_evidence": actual_execution,
                "shared_execution_condition_identity": shared,
                "offline_eval_replay": {
                    "items": [{"artifacts": {"research_snapshot": str(eval_path.as_posix())}}]
                },
            },
        }

    monkeypatch.setattr(
        eval_flow_helpers,
        "_build_rolling_research_account_evidence",
        lambda **_kwargs: _continuous_account_evidence(),
    )
    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    if pit_case == "pit_late":
        result = _execute_policy_raw_compare_sidecar(
            runtime_dir=runtime_dir,
            request_path=request_path,
            trader_type="trend",
            artifact_id="challenger_artifact",
        )
        assert result["status"] == "blocked", result.get("error")
        assert result["reason"] == "policy_raw_bound_market_env_identity_invalid"
        assert not replay_calls
        persisted = json.loads((sidecar_dir / "policy_raw_compare_result.json").read_text())
        assert eval_flow_helpers._validate_policy_raw_compare_report_identity(persisted)["status"] == "ok"
        assert not snapshot_runtime._active_snapshot_reader_locks()
        return

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="trend",
        artifact_id="challenger_artifact",
    )

    if scorecard_case:
        assert result["status"] == "error", result.get("reason")
        assert result["reason"] == "policy_raw_scorecard_cost_model_snapshot_mismatch"
        assert "compare_summary" not in result
        assert len(replay_calls) == 2
        assert not snapshot_runtime._active_snapshot_reader_locks()
        return
    if binding == "missing":
        assert result["reason"] == "formal_reference_replay_failed"
        assert "replay_bound_market_env_unavailable" in str(result["error"])
        assert not replay_calls and facts._BOUND_FACTS_FRAMES.get() is None
        assert not snapshot_runtime._active_snapshot_reader_locks()
        return
    if missing_end_index or empty_end_index:
        assert not replay_calls
        assert result["error"] == "policy_raw_snapshot_generation_coverage_missing"
        assert "evaluation_snapshot_input_receipt" not in json.loads(request_path.read_text())
        assert not snapshot_runtime._active_snapshot_reader_locks()
        return
    if execution_evidence != "normal":
        assert result["status"] == "error"
        if execution_evidence in {"market_missing", "market_changed", "sector_missing", "sector_changed"}:
            assert result["reason"] == "formal_reference_replay_failed"
            field = "sector_calibration" if execution_evidence.startswith("sector_") else "bound_market_env"
            assert result["error"] == f"policy_raw_actual_{field}_identity_mismatch"
        elif execution_evidence in {"missing", "risk_missing", "risk_changed", "policy_missing", "policy_changed"}:
            assert result["reason"] == "formal_reference_replay_failed"
            kind = "policy" if execution_evidence.startswith("policy_") else "risk"
            assert result["error"] == f"policy_raw_actual_{kind}_snapshot_mismatch"
        else:
            assert ("snapshot_input_receipt" if execution_evidence.startswith("receipt_") else "execution") in str(result["reason"])
        assert len(replay_calls) == 2
        assert not snapshot_runtime._active_snapshot_reader_locks()
        assert facts._BOUND_FACTS_FRAMES.get() is None
        return
    assert result["status"] == "executed", result.get("error")
    assert load_sector_env_calibration_snapshot()["calibration"] == {"heat_strength_high": 0.8, "heat_strength_low": -0.2}
    assert result["evidence_source"] == "research_paired_fair25d_fallback"
    compare_summary = _require_mapping(result["compare_summary"])
    incumbent_candidate = _require_mapping(result["incumbent_compare_candidate"])
    incumbent_summary = _require_mapping(incumbent_candidate["summary"])
    incumbent_execution = _require_mapping(result["incumbent_formal_reference_eval"])
    assert compare_summary["profitability_after_fee"] == 0.12
    assert incumbent_candidate["artifact_id"] == "incumbent_artifact"
    assert incumbent_summary["profitability_after_fee"] == 0.05
    assert incumbent_execution["evaluation_target_source"] == "policy_raw_seat_local"
    expected_identity = _paired_execution_evidence()["shared_execution_condition_identity"]
    expected_identity["evaluation_risk_config_snapshot"] = json.loads(request_path.read_text())["evaluation_risk_config_snapshot"]
    expected_identity["evaluation_policy_config_snapshot"] = json.loads(request_path.read_text())["evaluation_policy_config_snapshot"]
    expected_identity["content_digest"] = _execution_condition_digest({key: value for key, value in expected_identity.items()
                                                                      if key not in {"status", "reasons", "content_digest", "facts_only"}})
    assert incumbent_execution["shared_execution_condition_identity"] == expected_identity
    assert _require_mapping(compare_summary["formal_reference_eval"])["shared_execution_condition_identity"] == expected_identity
    if execution_lane == "research_iofast":
        actual_receipt = json.loads(request_path.read_text())["evaluation_snapshot_input_receipt"]
        assert incumbent_execution["evaluation_snapshot_input_receipt"] == actual_receipt
        assert _require_mapping(compare_summary["formal_reference_eval"])["evaluation_snapshot_input_receipt"] == actual_receipt
        assert _require_mapping(result["paired_input_digest_validation"])["evaluation_snapshot_input_receipt"] == actual_receipt
    assert {str(call["trajectory_output_dir"]) for call in replay_calls} == {
        str((sidecar_dir / "trajectories" / "challenger").as_posix()),
        str((sidecar_dir / "trajectories" / "incumbent").as_posix()),
    }
    assert len(replay_calls) == 2
    identities = [_require_mapping(_require_mapping(call["selection_identity"])["bound_market_env"]) for call in replay_calls]
    assert _require_mapping(identities[0]["trend"])["model_version_id"] == "incumbent_version"
    assert _require_mapping(identities[1]["trend"])["model_version_id"] == challenger_version
    assert len(disk_reads) == len(set(versions))
    assert facts._BOUND_FACTS_FRAMES.get() is None
    outside, diag = facts.load_bound_market_env_daily_facts_frame(index_symbol="000001.SH", model_version_id=challenger_version)
    assert diag["status"] == "ready"
    assert json.loads(outside.iloc[0]["market_env_probability_distribution_json"])["trend_up"] == 0.9
    persisted_request = json.loads(request_path.read_text())
    assert "selection_identity" not in persisted_request
    expected_market_env = {"incumbent": identities[0], "challenger": identities[1]}
    assert persisted_request["bound_market_env"] == expected_market_env
    assert incumbent_execution["bound_market_env"] == identities[0]
    assert _require_mapping(compare_summary["formal_reference_eval"])["bound_market_env"] == identities[1]
    # Read the real lane output through the real compare writer and consumer.
    from copy import deepcopy

    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_bound_market_env_digest

    with monkeypatch.context() as compare_patch:
        compare_patch.setattr(eval_flow_helpers, "_execute_formal_reference_eval_sidecar_impl", lambda **_kwargs: deepcopy(result))
        compared = _execute_policy_raw_compare_sidecar(
            runtime_dir=runtime_dir, request_path=request_path, trader_type="trend", artifact_id="challenger_artifact",
        )
    assert compared["status"] == "ready", compared.get("reason")
    challenger_execution_evidence = _require_mapping(
        _require_mapping(compared["compare_summary"])["policy_raw_execution_evidence"]
    )
    incumbent_execution_evidence = _require_mapping(
        _require_mapping(_require_mapping(compared["incumbent_compare_candidate"])["summary"])[
            "policy_raw_execution_evidence"
        ]
    )
    expected_execution_scopes = ["named_seat_execution_input_sha256_v2"]
    assert _require_mapping(challenger_execution_evidence["actual_execution_alignment"])[
        "execution_identity_scopes"
    ] == expected_execution_scopes
    assert _require_mapping(incumbent_execution_evidence["actual_execution_alignment"])[
        "execution_identity_scopes"
    ] == expected_execution_scopes
    from zservices.training.rl_training_runtime_schedule import extract_policy_raw_consensus_identity

    assert extract_policy_raw_consensus_identity(compared)["execution_identity_scopes"] == expected_execution_scopes
    assert compared["bound_market_env"] == expected_market_env
    sector_identities = [_require_mapping(_require_mapping(call["selection_identity"])["sector_calibration"]) for call in replay_calls]
    expected_sector = {"incumbent": sector_identities[0], "challenger": sector_identities[1]}
    assert compared["sector_calibration"] == expected_sector
    assert persisted_request["sector_calibration"] == expected_sector
    persisted_compare = json.loads((sidecar_dir / "policy_raw_compare_result.json").read_text())
    assert persisted_compare["bound_market_env"] == expected_market_env
    assert persisted_compare["sector_calibration"] == expected_sector
    assert resolve_policy_raw_bound_market_env_digest(persisted_compare)
    assert not snapshot_runtime._active_snapshot_reader_locks()
    assert len(refresh_calls) == (0 if execution_lane == "research_iofast" else 2)
    if execution_lane == "research_iofast":
        original_request = request_path.read_bytes()
        original_archive = sector_archive.read_bytes() if sector_archive is not None else None
        if sector_archive is not None and original_archive is not None:
            sector_archive.write_bytes(original_archive + b"\n")
        replay_calls.clear()
        changed_sector = _execute_formal_reference_eval_sidecar(
            runtime_dir=runtime_dir, request_path=request_path,
            trader_type="trend", artifact_id="challenger_artifact",
        )
        if sector_archive is not None and original_archive is not None:
            assert changed_sector["error"] == f"policy_raw_sector_calibration_archive_mismatch:{replay_days[0]}"
            sector_archive.write_bytes(original_archive)
        else:
            assert changed_sector["error"] == "policy_raw_sector_calibration_identity_mismatch"
        assert not replay_calls and request_path.read_bytes() == original_request
        assert not snapshot_runtime._active_snapshot_reader_locks()
        calibration_path.write_text(json.dumps({"calibration": {"heat_strength_high": 0.2, "heat_strength_low": -0.2}}))
        # Probability files changed above, while the generation receipt did not.
        replay_calls.clear()
        changed_market = _execute_formal_reference_eval_sidecar(
            runtime_dir=runtime_dir, request_path=request_path,
            trader_type="trend", artifact_id="challenger_artifact",
        )
        assert changed_market["reason"] == "formal_reference_replay_failed"
        assert changed_market["error"] == "policy_raw_bound_market_env_identity_mismatch"
        assert not replay_calls
        assert request_path.read_bytes() == original_request
        assert facts._BOUND_FACTS_FRAMES.get() is None
        assert not snapshot_runtime._active_snapshot_reader_locks()
        marker_path = unified_root / snapshot_runtime.SNAPSHOT_GENERATION_MARKER_NAME
        marker = json.loads(marker_path.read_text())
        marker_path.write_text(json.dumps({**marker, "generation_id": "new_generation"}))
        replay_calls.clear()
        changed = _execute_formal_reference_eval_sidecar(
            runtime_dir=runtime_dir, request_path=request_path,
            trader_type="trend", artifact_id="challenger_artifact",
        )
        assert changed["reason"] == "formal_reference_replay_failed"
        assert changed["error"] == "policy_raw_snapshot_generation_changed_recheck_required"
        assert not replay_calls
        assert request_path.read_bytes() == original_request
        assert not snapshot_runtime._active_snapshot_reader_locks()


@pytest.mark.parametrize("case", [
    "same", "changed", "missing", "empty_generation", "invalid_schema", "not_ready", "invalid_json", "old_coverage",
    "invalid_coverage", "nondate_coverage", "numeric_coverage", "list_coverage",
    "legacy_outputs", "legacy_trajectory", "invalid_receipt", "write_failure", "live_lane",
])
def test_policy_raw_snapshot_receipt_prevents_mixed_resume_inputs(monkeypatch, tmp_path: Path, case: str) -> None:
    from config.path_manager import get_path_manager
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.data import trad_data_snapshot_runtime as snapshot
    from zservices.trading.production_aligned_replay_service import build_request_fingerprint
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_snapshot_input_receipt

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: tmp_path)
    marker_path = tmp_path / snapshot.SNAPSHOT_GENERATION_MARKER_NAME
    marker = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready", "generation_id": "initial",
              "required_end_ymd": "20260622"}
    marker_path.write_text(json.dumps(marker), encoding="utf-8")
    for relative_path in ("raw/stock/stock_daily/daily/20260622_stock_daily.csv", "raw/index/daily/20260622_index_daily.csv"):
        daily_path = tmp_path / relative_path
        daily_path.parent.mkdir(parents=True)
        daily_path.write_text("trade_date\n20260622\n", encoding="utf-8")
    request_path = tmp_path / "request.json"
    request: dict[str, object] = {
        "start_date": "2026-05-18", "end_date": "2026-06-22",
        "generated_plan_root_base": str(tmp_path / "plans"),
        "trajectory_output_dir": str(tmp_path / "trajectories"),
    }
    request_path.write_text(json.dumps(request), encoding="utf-8")
    initial_bytes = request_path.read_bytes()
    if case in {"legacy_outputs", "legacy_trajectory"}:
        output = tmp_path / ("plans" if case == "legacy_outputs" else "trajectories")
        output.mkdir()
        (output / "old.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="legacy_outputs_without_snapshot_receipt"):
            bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
        assert request_path.read_bytes() == initial_bytes
        return
    if case == "write_failure":
        def fail_write(*_args, **_kwargs):
            raise OSError("isolated_request_write_failure")
        monkeypatch.setattr(AtomicFileWriter, "write_text", fail_write)
        with pytest.raises(OSError, match="isolated_request_write_failure"):
            bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
        assert "evaluation_snapshot_input_receipt" not in request
        assert request_path.read_bytes() == initial_bytes
        return
    receipt = bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    assert receipt["status"] == "ready"
    saved = request_path.read_bytes()
    request = json.loads(saved)
    identity = {"selection_identity": {"evaluation_snapshot_input_receipt": receipt}}
    fingerprint = build_request_fingerprint(request_payload=identity, current_incumbents_snapshot={})
    if case == "same":
        assert bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request) == receipt
        assert request_path.read_bytes() == saved
        marker_path.write_text(json.dumps({**marker, "generation_id": "next"}), encoding="utf-8")
        new_path = tmp_path / "new_request.json"
        new_request = {"start_date": request["start_date"], "end_date": request["end_date"]}
        new_path.write_text(json.dumps(new_request), encoding="utf-8")
        new_receipt = bind_policy_raw_snapshot_input_receipt(request_path=new_path, request_payload=new_request)
        new_fingerprint = build_request_fingerprint(
            request_payload={"selection_identity": {"evaluation_snapshot_input_receipt": new_receipt}},
            current_incumbents_snapshot={},
        )
        assert new_fingerprint != fingerprint
        return
    if case == "changed":
        marker_path.write_text(json.dumps({**marker, "generation_id": "next"}), encoding="utf-8")
    elif case == "missing":
        marker_path.unlink()
    elif case == "invalid_json":
        marker_path.write_text("{", encoding="utf-8")
    elif case == "live_lane":
        monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "scheduler")
    elif case == "invalid_receipt":
        request["evaluation_snapshot_input_receipt"] = None
    else:
        field, value = {
            "empty_generation": ("generation_id", ""), "invalid_schema": ("schema_version", "old"),
            "not_ready": ("status", "copying"),
            "old_coverage": ("required_end_ymd", "20260619"),
            "invalid_coverage": ("required_end_ymd", "garbage"), "nondate_coverage": ("required_end_ymd", "99999999"),
            "numeric_coverage": ("required_end_ymd", 20260622), "list_coverage": ("required_end_ymd", [20260622]),
        }[case]
        marker_path.write_text(json.dumps({**marker, field: value}), encoding="utf-8")
    with pytest.raises((ValueError, OSError)):
        bind_policy_raw_snapshot_input_receipt(request_path=request_path, request_payload=request)
    assert request_path.read_bytes() == saved


@pytest.mark.parametrize("case", ["new", "resume", "prior", "conflict", "legacy_plans", "legacy_trajectories",
                                  "null", "bad_hash", "partial", "nan", "old_schema", "bad_prior", "write_failure"])
def test_policy_raw_risk_binding_preserves_effective_input(monkeypatch, tmp_path: Path, case: str) -> None:
    from copy import deepcopy

    from strategies.risk.risk_manager import RiskManager
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_risk_config_snapshot,
        resolve_policy_raw_sidecar_risk_snapshot,
    )

    risk_path = tmp_path / "paper.json"
    monkeypatch.setattr(RiskManager, "PAPER_ACTIVE_RISK_OVERRIDES_PATH", risk_path)
    risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.4}}))
    path = tmp_path / "request.json"
    request = {"generated_plan_root_base": str(tmp_path / "plans")}
    path.write_text(json.dumps(request))
    if case.startswith("legacy_"):
        folder = tmp_path / "plans" if case == "legacy_plans" else tmp_path / "trajectories" / "incumbent"
        folder.mkdir(parents=True)
        (folder / "old.json").write_text("{}")
        before = path.read_bytes()
        with pytest.raises(ValueError, match="legacy_outputs_without_risk_snapshot"):
            bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request)
        assert path.read_bytes() == before
        return
    if case == "write_failure":
        def fail(*_args, **_kwargs):
            raise OSError("isolated_write_failure")
        monkeypatch.setattr(AtomicFileWriter, "write_text", fail)
        before = path.read_bytes()
        with pytest.raises(OSError, match="isolated_write_failure"):
            bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request)
        assert path.read_bytes() == before and "evaluation_risk_config_snapshot" not in request
        return
    snapshot = bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request)
    saved = path.read_bytes()
    assert json.loads(saved)["evaluation_risk_config_snapshot"] == snapshot
    risk_path.write_text(json.dumps({"scope": "paper_only", "params": {"max_position_size": 0.2}}))
    if case in {"new", "resume"}:
        assert bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request) == snapshot
        snapshot["config"]["max_position_size"] = 0.9
        assert resolve_policy_raw_sidecar_risk_snapshot(request_path=path, prior=None)["config"]["max_position_size"] == 0.4
        assert path.read_bytes() == saved
        return
    identity = _paired_execution_evidence()["shared_execution_condition_identity"]
    prior = {"policy_raw_compare": {"shared_execution_condition_identity": identity}}
    if case == "prior":
        seed2_path = tmp_path / "seed2.json"
        assert resolve_policy_raw_sidecar_risk_snapshot(request_path=seed2_path, prior=prior) == snapshot
        seed2_path.write_text(json.dumps({"evaluation_risk_config_snapshot": snapshot}))
        assert resolve_policy_raw_sidecar_risk_snapshot(request_path=seed2_path, prior=prior) == snapshot
        return
    if case == "bad_prior":
        identity["content_digest"] = "0" * 64
        with pytest.raises(ValueError, match="prior_risk_snapshot_identity_invalid"):
            resolve_policy_raw_sidecar_risk_snapshot(request_path=path, prior=prior)
        assert path.read_bytes() == saved
        return
    modified = deepcopy(snapshot)
    if case == "null":
        modified = None
    elif case == "bad_hash":
        modified["config_sha256"] = "0" * 64
    elif case == "old_schema":
        modified["schema_version"] = 0
    else:
        if case == "partial":
            modified["config"].pop("stop_loss_threshold")
        elif case == "nan":
            modified["config"]["stop_loss_threshold"] = float("nan")
        else:
            modified["config"]["max_position_size"] = 0.2
        modified["config_sha256"] = "invalid" if case == "nan" else _execution_condition_digest(modified["config"])
    path.write_text(json.dumps({**request, "evaluation_risk_config_snapshot": modified}))
    before = path.read_bytes()
    with pytest.raises(ValueError):
        resolve_policy_raw_sidecar_risk_snapshot(request_path=path, prior=prior if case == "conflict" else None)
    assert path.read_bytes() == before


@pytest.mark.parametrize("case", ["resume", "prior", "conflict", "null", "bad_hash", "empty", "old_schema", "nan", "legacy_plans", "legacy_trajectories", "write_failure"])
def test_policy_raw_serving_policy_binding_persists_original_source(monkeypatch, tmp_path, case):
    from copy import deepcopy

    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.trading import trading_policy_service as policy
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_risk_config_snapshot,
        resolve_policy_raw_sidecar_risk_snapshot,
    )

    source = json.loads(policy.SSOT_POLICY_CONFIG_PATH.read_text())
    source["stop_loss_policy"]["enabled"] = True
    source_path = tmp_path / "policy.json"
    source_path.write_text(json.dumps(source))
    monkeypatch.setattr(policy, "SSOT_POLICY_CONFIG_PATH", source_path)
    # This plan-only partial override must not become the serving policy source.
    plan_override = tmp_path / "plan.json"
    plan_override.write_text(json.dumps({"max_orders_per_trader_override": 2}))
    path = tmp_path / "request.json"
    request = {"trading_policy_override_path": str(plan_override)}
    path.write_text(json.dumps(request))
    if case.startswith("legacy_"):
        outputs = tmp_path / ("generated_plans" if case == "legacy_plans" else "trajectories") / "challenger"
        outputs.mkdir(parents=True)
        (outputs / "old.json").write_text("{}")
        before = path.read_bytes()
        with pytest.raises(ValueError, match="legacy_outputs_without_policy_snapshot"):
            bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request, kind="policy")
        assert path.read_bytes() == before
        return
    if case == "write_failure":
        def fail(*_args, **_kwargs):
            raise OSError("isolated_policy_write_failure")
        monkeypatch.setattr(AtomicFileWriter, "write_text", fail)
        before = path.read_bytes()
        with pytest.raises(OSError, match="isolated_policy_write_failure"):
            bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request, kind="policy")
        assert path.read_bytes() == before
        assert "evaluation_policy_config_snapshot" not in request
        return
    snapshot = bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request, kind="policy")
    saved = path.read_bytes()
    assert snapshot["config"] == source
    source["stop_loss_policy"]["enabled"] = False
    source_path.write_text(json.dumps(source))
    assert bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=request, kind="policy") == snapshot
    assert path.read_bytes() == saved
    if case == "resume":
        return
    identity = _paired_execution_evidence()["shared_execution_condition_identity"]
    identity["evaluation_policy_config_snapshot"] = deepcopy(snapshot)
    identity["content_digest"] = _execution_condition_digest({key: value for key, value in identity.items()
                                                             if key not in {"status", "reasons", "content_digest", "facts_only"}})
    prior = {"policy_raw_compare": {"shared_execution_condition_identity": identity}}
    if case == "prior":
        restored = json.loads(json.dumps(prior))
        assert resolve_policy_raw_sidecar_risk_snapshot(request_path=tmp_path / "seed2.json", prior=restored, kind="policy") == snapshot
        return
    invalid = deepcopy(snapshot)
    if case == "null":
        invalid = None
    elif case == "bad_hash":
        invalid["config_sha256"] = "0" * 64
    elif case == "old_schema":
        invalid["schema_version"] = 0
    else:
        if case == "empty":
            invalid["config"] = {}
        elif case == "nan":
            invalid["config"]["stop_loss_policy"]["min_bars"] = float("nan")
        else:
            invalid["config"]["stop_loss_policy"]["enabled"] = False
        invalid["config_sha256"] = "invalid" if case == "nan" else _execution_condition_digest(invalid["config"])
    path.write_text(json.dumps({**request, "evaluation_policy_config_snapshot": invalid}))
    before = path.read_bytes()
    for _attempt in range(2):
        with pytest.raises(ValueError):
            resolve_policy_raw_sidecar_risk_snapshot(request_path=path, prior=prior if case == "conflict" else None, kind="policy")
        assert path.read_bytes() == before


@pytest.mark.parametrize("kind", ["risk", "policy"])
@pytest.mark.parametrize("case", ["missing", "null", "bad_hash", "incomplete", "nonfinite", "changed"])
def test_raw_risk_binding_is_checked_by_actual_pair_and_seed_consumers(case, kind):
    from copy import deepcopy

    from zservices.training.rl_training_runtime_schedule import (
        extract_policy_raw_consensus_identity,
        validate_policy_raw_paired_execution_conditions,
    )

    normal = _paired_execution_evidence()
    mutated = deepcopy(normal)
    identity = mutated["shared_execution_condition_identity"]
    field = f"evaluation_{kind}_config_snapshot"
    snapshot = identity[field]
    if case == "missing":
        identity.pop(field)
    elif case == "null":
        identity[field] = None
    elif case == "bad_hash":
        snapshot["config_sha256"] = "0" * 64
    else:
        if case == "incomplete":
            if kind == "risk":
                snapshot["config"].pop("stop_loss_threshold")
            else:
                snapshot["config"].clear()
        elif case == "nonfinite":
            snapshot["config"]["stop_loss_threshold"] = "nan" if kind == "risk" else float("nan")
        else:
            if kind == "risk":
                snapshot["config"]["max_position_size"] = 0.2
            else:
                snapshot["config"]["stop_loss_policy"]["enabled"] = False
        snapshot["config_sha256"] = "invalid" if kind == "policy" and case == "nonfinite" else _execution_condition_digest(snapshot["config"])
    identity["content_digest"] = "invalid" if kind == "policy" and case == "nonfinite" else _execution_condition_digest({key: value for key, value in identity.items()
                                                             if key not in {"status", "reasons", "content_digest", "facts_only"}})
    result = validate_policy_raw_paired_execution_conditions(challenger=normal, incumbent=mutated)
    assert result["status"] == "error"
    key = "shared_execution_condition_content_digest"
    current = extract_policy_raw_consensus_identity({"policy_raw_compare": normal})
    old = extract_policy_raw_consensus_identity({"policy_raw_compare": mutated})
    assert current[key]
    assert old[key] != current[key]
    if case != "changed":
        assert old[key] == ""


@pytest.mark.parametrize("kind", ["risk", "policy"])
def test_raw_risk_first_binding_serializes_concurrent_callers(monkeypatch, tmp_path, kind):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from zservices.training import rl_serving_runtime_observation as observation
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_risk_config_snapshot

    field = f"evaluation_{kind}_config_snapshot"
    snapshot = _paired_execution_evidence()["shared_execution_condition_identity"][field]
    entered, release, second_started = Event(), Event(), Event()
    calls = []

    def capture_once():
        calls.append(True)
        entered.set()
        assert release.wait(5)
        return snapshot["config"], snapshot

    monkeypatch.setattr(observation, f"capture_initial_{kind}_config_snapshot", capture_once)
    path = tmp_path / "request.json"
    path.write_text("{}")

    def bind(second=False):
        if second:
            second_started.set()
        payload = {}
        result = bind_policy_raw_risk_config_snapshot(request_path=path, request_payload=payload, kind=kind)
        assert payload[field] == result
        return result

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(bind)
        assert entered.wait(5)
        second = pool.submit(bind, True)
        assert second_started.wait(5)
        release.set()
        assert first.result(timeout=5) == second.result(timeout=5) == snapshot
    assert len(calls) == 1
    assert json.loads(path.read_text())[field] == snapshot


@pytest.mark.parametrize("case", ["new", "repeat", "generation_changed", "bad_prior", "window_changed", "bound_then_generation_changed",
                                  "legacy_plans", "legacy_trajectories", "missing_request_legacy_plans", "missing_request_legacy_trajectories"])
def test_seed2_sidecar_preserves_seed1_real_snapshot_receipt_before_lane_writes(monkeypatch, tmp_path: Path, case: str) -> None:
    from config.path_manager import get_path_manager
    from zservices.data import trad_data_snapshot_runtime as snapshot
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_snapshot_input_receipt,
        resolve_policy_raw_sidecar_snapshot_receipt,
    )

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: tmp_path)
    marker_path = tmp_path / snapshot.SNAPSHOT_GENERATION_MARKER_NAME
    marker = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready", "generation_id": "seed1",
              "required_end_ymd": "20260622"}
    marker_path.write_text(json.dumps(marker), encoding="utf-8")
    for relative_path in ("raw/stock/stock_daily/daily/20260622_stock_daily.csv", "raw/index/daily/20260622_index_daily.csv"):
        daily_path = tmp_path / relative_path
        daily_path.parent.mkdir(parents=True)
        daily_path.write_text("trade_date\n20260622\n", encoding="utf-8")
    days = _fair25_days("2026-06-22")
    request1 = {"start_date": _fair_replay_days("2026-06-22")[0], "end_date": days[-1]}
    path1 = tmp_path / "seed1.json"
    path1.write_text(json.dumps(request1), encoding="utf-8")
    receipt = bind_policy_raw_snapshot_input_receipt(request_path=path1, request_payload=request1)
    prior = {"policy_raw_compare": {"status": "ready", "compare_window_start": days[0], "compare_window_end": days[-1],
                                   "evaluation_snapshot_input_receipt": receipt}}
    request2 = tmp_path / "policy_raw_compare" / "policy_raw_compare_request.json"
    request2.parent.mkdir()
    if case not in {"new", "bound_then_generation_changed"} and not case.startswith("missing_request_"):
        existing_receipt = receipt
        if case == "generation_changed":
            marker_path.write_text(json.dumps({**marker, "generation_id": "seed2"}), encoding="utf-8")
            new_path = tmp_path / "new.json"
            new_request = dict(request1)
            new_request.pop("evaluation_snapshot_input_receipt")
            new_path.write_text(json.dumps(new_request), encoding="utf-8")
            existing_receipt = bind_policy_raw_snapshot_input_receipt(request_path=new_path, request_payload=new_request)
        request2.write_text(json.dumps({"evaluation_snapshot_input_receipt": existing_receipt}), encoding="utf-8")
    if "legacy_" in case:
        folder = "trajectories" if case.endswith("trajectories") else "generated_plans"
        old_outputs = request2.parent / folder / "challenger"
        old_outputs.mkdir(parents=True)
        (old_outputs / "old.json").write_text("{}", encoding="utf-8")
        if not case.startswith("missing_request_"):
            request2.write_text("{}", encoding="utf-8")
    if case == "bound_then_generation_changed":
        inherited = resolve_policy_raw_sidecar_snapshot_receipt(request_path=request2, prior=prior, evaluation_days=days)
        seed2 = {"start_date": request1["start_date"], "end_date": request1["end_date"],
                 "evaluation_snapshot_input_receipt": inherited}
        request2.write_text(json.dumps(seed2), encoding="utf-8")
        before = request2.read_bytes()
        marker_path.write_text(json.dumps({**marker, "generation_id": "next"}), encoding="utf-8")
        with pytest.raises(ValueError, match="generation_changed_recheck_required"):
            bind_policy_raw_snapshot_input_receipt(request_path=request2, request_payload=seed2)
        assert request2.read_bytes() == before
        assert seed2["evaluation_snapshot_input_receipt"] == receipt
        return
    if case == "bad_prior":
        prior["policy_raw_compare"]["evaluation_snapshot_input_receipt"] = {**receipt, "content_digest": "0" * 64}
    if case == "window_changed":
        days = _fair25_days("2026-06-23")
    before = request2.read_bytes() if request2.exists() else None
    if case in {"new", "repeat"}:
        for _ in range(2):
            assert resolve_policy_raw_sidecar_snapshot_receipt(request_path=request2, prior=prior, evaluation_days=days) == receipt
        assert (request2.read_bytes() if request2.exists() else None) == before
        return
    lane_calls = []
    monkeypatch.setattr(eval_flow_helpers, "_build_formal_reference_eval_sidecar_contract", lambda **kwargs: lane_calls.append(kwargs))
    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=tmp_path, run_id="seed2", trader_type="trend", as_of_date=days[-1], artifact_id="candidate",
        challenger_compare_summary={}, challenger_compare_score=0.0, promotion_decision={}, compatibility_signature={},
        fair25d_trading_days=days, relative_cross_seed_prior=prior,
    )
    assert result["status"] == "blocked"
    assert not lane_calls
    assert (request2.read_bytes() if request2.exists() else None) == before


@pytest.mark.parametrize("failure", [RuntimeError, KeyboardInterrupt])
def test_paired_sidecar_releases_snapshot_lease_after_replay_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, failure: type[BaseException],
) -> None:
    import zservices.data.trad_data_snapshot_runtime as snapshot_runtime

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(tmp_path / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "readers")
    monkeypatch.setattr(eval_flow_helpers, "_ensure_replay_services_configured_for_sidecar", lambda: None)
    request_path = tmp_path / "request.json"
    request_path.write_text(json.dumps({
        **_formal_reference_window_fields("2026-06-22"),
        "account_snapshot_root": "runtime_data/research_accounts/cash_200000_demo",
        "incumbent_trader_rl_serving_registry_override_path": "isolated_incumbent.json",
    }), encoding="utf-8")
    calls: list[bool] = []

    def fail_replay(**_kwargs: object) -> dict[str, object]:
        calls.append(True)
        assert len(snapshot_runtime._active_snapshot_reader_locks()) == 1
        raise failure("isolated_replay_failure")

    monkeypatch.setattr(eval_flow_helpers, "generate_production_aligned_replay_report", fail_replay)
    if failure is KeyboardInterrupt:
        with pytest.raises(KeyboardInterrupt, match="isolated_replay_failure"):
            _execute_formal_reference_eval_sidecar(
                runtime_dir=tmp_path, request_path=request_path,
                trader_type="trend", artifact_id="isolated_candidate",
            )
    else:
        result = _execute_formal_reference_eval_sidecar(
            runtime_dir=tmp_path, request_path=request_path,
            trader_type="trend", artifact_id="isolated_candidate",
        )
        assert result["status"] == "error"
        assert result["reason"] == "formal_reference_replay_failed"
    assert calls == [True]
    assert not snapshot_runtime._active_snapshot_reader_locks()


def test_paired_sidecar_refresh_barrier_failure_precedes_request_and_result_writes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from functools import partial

    import zservices.data.trad_data_snapshot_runtime as snapshot_runtime
    import zservices.training.rl_training_runtime_training_setup_helpers as setup_helpers

    monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_REFRESH_LOCK_PATH", str(tmp_path / "refresh.lock"))
    monkeypatch.setattr(snapshot_runtime, "SNAPSHOT_READER_LOCK_DIR", tmp_path / "readers")
    monkeypatch.setattr(setup_helpers, "hold_unified_snapshot_read_lease", partial(
        snapshot_runtime.hold_unified_snapshot_read_lease, wait_timeout_seconds=1, wait_poll_seconds=0.2,
    ))
    request_path = tmp_path / "sidecar" / "missing_request.json"
    barrier = snapshot_runtime.try_acquire_process_lock(path=snapshot_runtime.SNAPSHOT_REFRESH_LOCK_PATH)
    assert barrier is not None
    try:
        for _attempt in range(2):
            with pytest.raises(RuntimeError, match="snapshot_refresh_busy_before_reader_start"):
                _execute_formal_reference_eval_sidecar(
                    runtime_dir=tmp_path, request_path=request_path,
                    trader_type="trend", artifact_id="isolated_candidate",
                )
            assert not request_path.parent.exists()
            assert not snapshot_runtime._active_snapshot_reader_locks()
    finally:
        barrier.release()
    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=tmp_path, request_path=request_path,
        trader_type="trend", artifact_id="isolated_candidate",
    )
    assert result["reason"] == "formal_reference_request_missing_or_invalid"
    assert not snapshot_runtime._active_snapshot_reader_locks()


@pytest.mark.parametrize("change", ["same", "inside", "append", "unused", "legacy", "disabled", "missing", "probe", "probe_missing", "manifest_missing"])
def test_replay_bound_market_env_identity_controls_resume_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, change: str,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.trading import production_aligned_replay_service as replay
    from zservices.trading.replay import index_service
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.training.rl_training_runtime_market_env import _ensure_market_env_probability_feature_columns
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_bound_market_env_identity

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    monkeypatch.setattr(
        index_service,
        "_load_replay_generation_base_config",
        lambda: TradingPlanGenerationConfig(candidate_ohlcv_lookback_days=7),
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {
        "enable_market_env_features": change != "disabled",
        "market_env_model_version_id": "fixture_version",
        "market_env_features": {"index_symbol": "000001.SH", "lookback_days": 20},
        "observation_contract": {
            "feature_count": 485, "enable_market_env_features": change != "disabled",
            "enable_market_env_probe_features": change in {"probe", "probe_missing"},
        },
        "market_env_probe_features": {"feature_names": [" probe_a "]},
    }}), encoding="utf-8")
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"incumbents": {"trend": {"manifest_path": str(manifest_path)}}}), encoding="utf-8")
    facts_path = tmp_path / "market_env_daily_facts__000001.SH__fixture_version.csv"
    distribution = json.dumps({"high_volatility": 0.1, "low_volatility": 0.1, "trend_up": 0.2, "trend_down": 0.3, "neutral": 0.3})
    fixture_dates = _market_env_calendar_days(tmp_path, monkeypatch, "2025-10-04", "2026-01-10")
    _write_paired_raw_index(tmp_path, monkeypatch, fixture_dates)
    frame = pd.DataFrame({
        "trade_date": fixture_dates,
        "market_env_model_version_id": ["fixture_version"] * len(fixture_dates),
        "market_env_probability_distribution_json": [distribution] * len(fixture_dates),
        "unused_notes": ["before"] * len(fixture_dates),
        "probe_a": [0.1] * len(fixture_dates),
    })
    if change != "legacy":
        frame = _ensure_market_env_probability_feature_columns(frame)
    frame.to_csv(facts_path, index=False)
    original_registry = registry_path.read_bytes()

    def fingerprint() -> str:
        identity = build_replay_bound_market_env_identity(
            registry_path=str(registry_path), trader_types=["trend"], plan_dates=["2026-01-09", "2026-01-10"],
        )
        return replay.build_request_fingerprint(
            request_payload={"selection_identity": {"bound_market_env": identity}}, current_incumbents_snapshot=None,
        )

    before = fingerprint()
    if change == "missing":
        monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path / "absent")
        with pytest.raises(ValueError, match="replay_bound_market_env_unavailable"):
            fingerprint()
        assert registry_path.read_bytes() == original_registry
        return
    if change == "probe_missing":
        frame.drop(columns=["probe_a"]).to_csv(facts_path, index=False)
        with pytest.raises(ValueError, match="replay_bound_market_env_features_missing:trend:probe_a"):
            fingerprint()
        assert registry_path.read_bytes() == original_registry
        return
    if change == "manifest_missing":
        manifest_path.write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="replay_market_env_manifest_missing_or_invalid:trend"):
            fingerprint()
        assert registry_path.read_bytes() == original_registry
        return
    target_idx = len(frame) - 2
    if change in {"inside", "disabled"}:
        frame.loc[target_idx, "market_env_prob_trend_up"] = 0.25
        frame.loc[target_idx, "market_env_prob_trend_down"] = 0.25
    elif change == "append":
        extra = frame.iloc[[-1]].copy()
        extra["trade_date"] = "2026-01-11"
        frame = pd.concat([frame, extra], ignore_index=True)
    elif change == "unused":
        frame["unused_notes"] = "after"
        frame.loc[0, "market_env_prob_trend_up"] = 0.8
    elif change == "legacy":
        frame.loc[target_idx, "market_env_probability_distribution_json"] = json.dumps({
            "high_volatility": 0.1, "low_volatility": 0.1, "trend_up": 0.25, "trend_down": 0.25, "neutral": 0.3,
        })
    elif change == "probe":
        frame.loc[target_idx, "probe_a"] = 0.9
    frame.to_csv(facts_path, index=False)
    after = fingerprint()
    changed = change in {"inside", "legacy", "probe"}
    assert (before != after) is changed
    # A resume lookup uses the new fingerprint's root and cannot see the old plan.
    old_root = tmp_path / before
    old_plan = replay.plan_path_for(plan_root=old_root, as_of=date(2026, 1, 10), trader_type="trend")
    old_plan.parent.mkdir(parents=True)
    old_plan.write_text("{}", encoding="utf-8")
    assert replay._plan_exists_for_all_traders(plan_root=tmp_path / after, as_of="2026-01-10", trader_types=["trend"]) is (not changed)
    assert fingerprint() == after
    assert registry_path.read_bytes() == original_registry


@pytest.mark.parametrize(
    ("gap", "allow_research", "rebuild_expected"),
    [
        ("tail", False, False),
        ("tail", True, True),
        ("interior", True, False),
        ("start", True, False),
        ("duplicate_and_tail", True, False),
    ],
)
def test_replay_bound_market_env_identity_only_rebuilds_research_tail_gap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, gap: str, allow_research: bool, rebuild_expected: bool,
) -> None:
    from zservices.market_env import daily_facts_runtime as facts
    from zservices.trading.replay import index_service
    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        build_replay_bound_market_env_identity,
    )

    monkeypatch.setattr(facts, "MARKET_ENV_DAILY_FACTS_DIR", tmp_path)
    monkeypatch.setattr(
        index_service,
        "_load_replay_generation_base_config",
        lambda: TradingPlanGenerationConfig(candidate_ohlcv_lookback_days=7),
    )
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "enable_market_env_features": True,
                    "market_env_model_version_id": "fixture_version",
                    "market_env_features": {"index_symbol": "000001.SH", "lookback_days": 20},
                    "observation_contract": {"feature_count": 485, "enable_market_env_features": True},
                }
            }
        ),
        encoding="utf-8",
    )
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(
        json.dumps({"incumbents": {"trend": {"manifest_path": str(manifest_path)}}}),
        encoding="utf-8",
    )
    complete_dates = _market_env_calendar_days(tmp_path, monkeypatch, "2025-10-04", "2026-01-12")
    _write_paired_raw_index(tmp_path, monkeypatch, complete_dates)
    complete_frame = pd.DataFrame(
        {
            "trade_date": pd.to_datetime(complete_dates),
            "market_env_model_version_id": "fixture_version",
            "market_env_probability_distribution_json": "{}",
        }
    )
    if gap == "interior":
        incomplete = complete_frame.drop(index=20)
    elif gap == "start":
        incomplete = complete_frame.loc[complete_frame["trade_date"] > "2025-10-20"]
    else:
        incomplete = complete_frame.iloc[:-1]
        if gap == "duplicate_and_tail":
            incomplete = pd.concat([incomplete, incomplete.iloc[[20]]], ignore_index=True)
    facts_path = tmp_path / "market_env_daily_facts__000001.SH__fixture_version.csv"
    incomplete.to_csv(facts_path, index=False)
    original = facts_path.read_bytes()
    rebuilds: list[str] = []

    def rebuild(
        *, model_version_id: str, index_symbol: str, as_of_date: str, lookback_days: int,
    ) -> tuple[pd.DataFrame, dict[str, object]]:
        assert (model_version_id, index_symbol, as_of_date, lookback_days) == (
            "fixture_version", "000001.SH", "2026-01-12", 20,
        )
        rebuilds.append(model_version_id)
        return complete_frame.set_index("trade_date"), {"status": "ready"}

    monkeypatch.setattr(facts, "build_market_env_daily_facts_frame_for_model_version", rebuild)

    def bind() -> dict[str, object]:
        return build_replay_bound_market_env_identity(
            registry_path=str(registry_path),
            trader_types=["trend"],
            plan_dates=["2026-01-09", "2026-01-12"],
            allow_research_bound_facts=allow_research,
        )

    if rebuild_expected:
        identity = _require_mapping(bind()["trend"])
        assert identity["model_version_id"] == "fixture_version"
        assert identity["range_end"] == "2026-01-12"
        assert rebuilds == ["fixture_version"]
    else:
        with pytest.raises(
            ValueError,
            match="replay_bound_market_env_unavailable:trend:bound_trade_date_coverage_invalid",
        ):
            bind()
        assert not rebuilds
    assert facts_path.read_bytes() == original


@pytest.mark.parametrize("change", ["same", "high", "low", "unused", "missing", "bad_json", "zero", "raw7", "disabled", "contract_enabled", "contract_disabled"])
def test_replay_sector_calibration_identity_controls_resume_root(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, change: str,
) -> None:
    from zservices.sector.sector_feature_provider import freeze_sector_env_calibration_snapshot
    from zservices.trading import production_aligned_replay_service as replay
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_sector_calibration_identity

    monkeypatch.chdir(tmp_path)
    calibration_path = tmp_path / "runtime_data" / "sector_env_model_last.json"
    calibration_path.parent.mkdir()
    calibration_path.write_text(json.dumps({"model_version_id": "before", "calibration": {
        "heat_strength_high": 0.2, "heat_strength_low": -0.2,
    }}))
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {
        "enable_sector_features": change not in {"disabled", "contract_enabled"},
        "observation_contract": {
            "feature_count": 485,
            "enable_sector_features": change not in {"disabled", "contract_disabled"},
            "enable_sector_raw_facts": change == "raw7",
        },
    }}))
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"incumbents": {"trend": {"manifest_path": str(manifest_path)}}}))
    original_registry = registry_path.read_bytes()

    def fingerprint() -> str:
        identity = build_replay_sector_calibration_identity(registry_path=str(registry_path), trader_types=["trend"])
        return replay.build_request_fingerprint(
            request_payload={"selection_identity": {"sector_calibration": identity}}, current_incumbents_snapshot=None,
        )

    before = fingerprint()
    # The current scope's consumers and identity must see the same initial value.
    with freeze_sector_env_calibration_snapshot():
        if change == "missing":
            calibration_path.unlink()
        elif change == "bad_json":
            calibration_path.write_text("{")
        else:
            calibration_path.write_text(json.dumps({"model_version_id": "after", "calibration": {
                "heat_strength_high": 0 if change == "zero" else (0.8 if change in {"high", "raw7", "disabled", "contract_enabled", "contract_disabled"} else 0.2),
                "heat_strength_low": -0.8 if change == "low" else -0.2,
                "unused": "changed",
            }}))
        assert fingerprint() == before
    after = fingerprint()
    changed = change in {"high", "low", "contract_enabled"}
    assert (before != after) is changed
    old_root = tmp_path / before
    old_plan = replay.plan_path_for(plan_root=old_root, as_of=date(2026, 1, 10), trader_type="trend")
    old_plan.parent.mkdir(parents=True)
    old_plan.write_text("{}")
    assert replay._plan_exists_for_all_traders(plan_root=tmp_path / after, as_of="2026-01-10", trader_types=["trend"]) is (not changed)
    assert fingerprint() == after
    assert registry_path.read_bytes() == original_registry


@pytest.mark.parametrize("enabled", [True, False])
def test_replay_sector_identity_preserves_invalid_threshold_consumption_boundary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, enabled: bool,
) -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_sector_calibration_identity

    monkeypatch.chdir(tmp_path)
    calibration_path = tmp_path / "runtime_data" / "sector_env_model_last.json"
    calibration_path.parent.mkdir()
    calibration_path.write_text(json.dumps({"calibration": {"heat_strength_high": [0.8]}}))
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps({"metadata": {"observation_contract": {
        "feature_count": 485, "enable_sector_features": enabled,
    }}}))
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"incumbents": {"trend": {"manifest_path": str(manifest_path)}}}))
    if enabled:
        with pytest.raises(TypeError, match="sector_heat_threshold_requires_json_number_or_numeric_string"):
            build_replay_sector_calibration_identity(registry_path=str(registry_path), trader_types=["trend"])
    else:
        assert build_replay_sector_calibration_identity(registry_path=str(registry_path), trader_types=["trend"]) == {"trend": {"status": "unused"}}


@pytest.mark.parametrize("mode", ["enabled", "disabled", "raw7"])
def test_replay_frozen_sector_calibration_identity_is_lane_local_and_ignores_latest(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, mode: str,
) -> None:
    from zservices.trading import production_aligned_replay_service as replay
    from zservices.training.rl_training_runtime_training_setup_helpers import build_replay_sector_calibration_identity

    monkeypatch.chdir(tmp_path)
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir()
    latest = runtime_root / "sector_env_model_last.json"
    latest.write_text(json.dumps({"calibration": {"heat_strength_high": 0.9, "heat_strength_low": -0.9}}))
    paths = {lane: tmp_path / f"{lane}.json" for lane in ("trend", "explorer")}
    metadata = {}
    for lane, high in (("trend", 0.3), ("explorer", 0.6)):
        metadata[lane] = {
            "observation_contract": {
                "feature_count": 485,
                "enable_sector_features": mode != "disabled",
                "enable_sector_raw_facts": mode == "raw7",
            },
            "sector_features": {"calibration": {
                "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
                "ready": True,
                "model_version_id": f"{lane}-calibration",
                "calibration": {"heat_strength_high": high, "heat_strength_low": -0.2},
            }},
        }
        paths[lane].write_text(json.dumps({"metadata": metadata[lane]}))
    registry_path = tmp_path / "registry.json"
    registry_path.write_text(json.dumps({"incumbents": {
        lane: {"manifest_path": str(path)} for lane, path in paths.items()
    }}))
    registry_before = registry_path.read_bytes()

    def identity():
        return build_replay_sector_calibration_identity(
            registry_path=str(registry_path), trader_types=["trend", "explorer"],
        )

    def fingerprint(value):
        return replay.build_request_fingerprint(
            request_payload={"selection_identity": {"sector_calibration": value}},
            current_incumbents_snapshot=None,
        )

    initial = identity()
    if mode == "enabled":
        assert initial == {
            "trend": {"binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION, "heat_strength_high": 0.3, "heat_strength_low": -0.2},
            "explorer": {"binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION, "heat_strength_high": 0.6, "heat_strength_low": -0.2},
        }
    else:
        assert initial == {lane: {"status": "unused"} for lane in paths}
    for replacement in (json.dumps({"calibration": {"heat_strength_high": -0.1, "heat_strength_low": -0.8}}), "{"):
        latest.write_text(replacement)
        assert identity() == initial
        assert fingerprint(identity()) == fingerprint(initial)
    latest.unlink()
    assert identity() == initial

    metadata["trend"]["sector_features"]["calibration"]["calibration"]["heat_strength_high"] = 0.4
    paths["trend"].write_text(json.dumps({"metadata": metadata["trend"]}))
    after = identity()
    assert after["explorer"] == initial["explorer"]
    assert (after["trend"] != initial["trend"]) is (mode == "enabled")
    assert (fingerprint(after) != fingerprint(initial)) is (mode == "enabled")
    assert registry_path.read_bytes() == registry_before


def test_execute_formal_reference_eval_sidecar_rejects_window_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history = runtime_dir / "trading_plan_offline_eval_history" / "demo.json"
    offline_eval_history.parent.mkdir(parents=True, exist_ok=True)
    offline_eval_history.write_text(
        json.dumps(
            {
                "window_end": "2026-06-26",
                "inputs": {"artifact_identity": "research_formal_current_protected"},
                "trend__25": {
                    "window_start": "2026-05-25",
                    "window_end": "2026-06-26",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "candidate": {
                        "metrics": {
                            "total_return": 0.08,
                            "max_drawdown": -0.05,
                            "win_rate": 0.58,
                            "profit_factor": 1.8,
                            "sharpe_ratio": 1.2,
                            "final_value": 108000.0,
                            "fees_total": 120.0,
                            "trade_count": 7,
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-07-03"),
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_replay(**_: object) -> dict[str, object]:
        return {
            "status": "ok",
            "results": {
                "effective_plan_root": "runtime_data/generated/demo/abc",
                "fairness_window_qualification": {
                    "status": "ok",
                    "can_be_used_for_replace_decision": True,
                    "required_for_replace_decision": True,
                },
                "offline_eval_replay": {
                    "items": [
                        {
                            "artifacts": {
                                "research_snapshot": str(offline_eval_history.as_posix()),
                            }
                        }
                    ]
                },
            },
        }

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        _fake_replay,
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="trend",
        artifact_id="trend_candidate_artifact",
    )

    assert result["status"] == "error"
    assert result["reason"] == "formal_reference_offline_eval_window_mismatch"
    assert result["requested_window_end"] == "2026-07-03"
    assert result["compare_window_end"] == "2026-06-26"


def test_execute_formal_reference_eval_sidecar_surfaces_replay_failure_reason(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    runtime_dir = tmp_path / "runtime_data"
    run_dir = runtime_dir / "training_runs" / "demo_run"
    run_dir.mkdir(parents=True, exist_ok=True)
    request_path = run_dir / "formal_reference_eval" / "formal_reference_eval_request.json"
    request_path.parent.mkdir(parents=True, exist_ok=True)
    request_path.write_text(
        json.dumps(
            {
                **_formal_reference_window_fields("2026-06-22"),
                "trader_types": ["stable", "trend", "opportunistic", "explorer"],
                "horizons": [25],
                "replay_mode": "rebuild_all_with_current_incumbents",
                "window_sampling": "latest_only",
                "plan_root": "reports/trader_plans",
                "snapshot_root": "runtime_data/stock_selection_history",
                "generated_plan_root_base": "runtime_data/generated/demo",
                "account_snapshot_root": "runtime_data/research_accounts/demo",
                "write_reports": True,
                "retention_days": 365,
                "refresh_derived": False,
                "dry_run": False,
                "prepare_only": False,
                "use_resume": True,
                "request_source": "test",
                "runtime_channel": "research_demo",
                "alignment_mode": "formal-current",
                "trader_rl_serving_registry_override_path": "runtime_data/override.json",
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "zservices.training.rl_training_runtime_eval_flow_helpers.generate_production_aligned_replay_report",
        lambda **_: {
            "status": "error",
            "reason": "no_complete_plan_days_in_range",
            "results": {},
        },
    )

    result = _execute_formal_reference_eval_sidecar(
        runtime_dir=runtime_dir,
        request_path=request_path,
        trader_type="explorer",
        artifact_id="explorer_candidate_artifact",
    )

    assert result["status"] == "error"
    assert result["reason"] == "formal_reference_replay_not_ready"
    assert result["replay_report_status"] == "error"
    assert result["replay_report_reason"] == "no_complete_plan_days_in_range"


def test_build_formal_reference_compare_summary_reads_results_wrapped_payload() -> None:
    offline_eval_payload = {
        "window_end": "2026-06-22",
        "results": {
            "explorer__25": {
                "window_start": "2026-05-19",
                "window_end": "2026-06-22",
                "horizon": 25,
                "plan_coverage_ratio": 1.0,
                "effective_25d_evidence": {"status": "ok"},
                "candidate": {
                    "replay_mode": "formal_current_order_based_v1",
                    "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                    "metrics": {
                        "total_return": 0.12,
                        "max_drawdown": -0.05,
                        "win_rate": 0.58,
                        "profit_factor": 1.8,
                        "sharpe_ratio": 1.2,
                        "final_value": 112000.0,
                        "trade_count": 7,
                    },
                    "execution_diagnostics": {"cost": {"fees_total": 120.0}},
                },
            }
        },
    }

    summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline_eval_payload,
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={"results": {"effective_plan_root": "runtime_data/generated/demo/abc"}},
        formal_reference_eval={
            "status": "executed",
            "reason": "test",
            "engine_family": "unified_training_evaluator_real_daily_backtest",
        },
    )

    assert summary["status"] == "ready"
    assert summary["profitability_after_fee"] == 0.12
    assert "rolling_20d_profitability_after_fee_p50" not in summary
    assert summary["turnover_cost_ratio"] == pytest.approx(120.0 / 112000.0)
    assert (
        summary["turnover_cost_ratio_source"]
        == "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value"
    )

    cost_diag = offline_eval_payload["results"]["explorer__25"]["candidate"]["execution_diagnostics"]["cost"]
    cost_diag.pop("fees_total")
    cost_diag["turnover"] = 0.3
    missing_fee_summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline_eval_payload,
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={},
        formal_reference_eval={"status": "executed"},
    )
    assert missing_fee_summary["status"] == "ready"
    assert missing_fee_summary["quality_gate_passed"] is True
    assert missing_fee_summary["profitability_after_fee"] == 0.12
    assert missing_fee_summary["turnover_cost_ratio"] is None
    assert (
        missing_fee_summary["turnover_cost_ratio_source"]
        == "unavailable_missing_or_invalid_fees_total_or_final_value"
    )
    cost_diag["fees_total"] = 0.0
    zero_fee_summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline_eval_payload,
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={},
        formal_reference_eval={"status": "executed"},
    )
    assert zero_fee_summary["turnover_cost_ratio"] == 0.0
    assert (
        zero_fee_summary["turnover_cost_ratio_source"]
        == "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value"
    )
    cost_diag["fees_total"] = 120.0

    candidate = offline_eval_payload["results"]["explorer__25"]["candidate"]
    for version in (None, "legacy"):
        if version is None:
            candidate.pop("buy_quantity_contract_version")
        else:
            candidate["buy_quantity_contract_version"] = version
        stale = _build_formal_reference_compare_summary(
            offline_eval_payload=offline_eval_payload, trader_type="explorer", artifact_id="demo_artifact",
            fairness_window_qualification={"status": "ok", "can_be_used_for_replace_decision": True},
            replay_report={}, formal_reference_eval={"status": "executed"},
        )
        assert stale["status"] == "degraded"
        assert stale["execution_semantics_ok"] is False
        assert stale["quality_gate_passed"] is False


def test_temporal_oos_qualification_keeps_overlap_diagnostic_only() -> None:
    qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        challenger_training_as_of_date="2026-07-30",
        compare_window_start="2026-06-26",
        compare_window_end="2026-07-30",
    )

    assert qualification["status"] == "research_current_overlap"
    assert qualification["can_be_used_for_replace_decision"] is False
    assert qualification["temporal_oos_status"] == "research_current_overlap"


def test_temporal_oos_qualification_accepts_strict_post_training_window() -> None:
    qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        challenger_training_as_of_date="2026-07-24",
        compare_window_start="2026-07-27",
        compare_window_end="2026-07-31",
    )

    assert qualification["status"] == "ok"
    assert qualification["can_be_used_for_replace_decision"] is True
    assert qualification["temporal_oos_status"] == "ok"


def test_formal_reference_summary_accepts_explicit_recent_fair25d_facts() -> None:
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload={
            "window_end": "2026-10-30",
            "results": {
                "stable__25": {
                    "window_start": "2026-09-18",
                    "window_end": "2026-10-30",
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {"status": "ok"},
                    "candidate": {
                        "replay_mode": "policy_raw_order_based_v1",
                        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS,
                        "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                        "metrics": {"total_return": 0.03, "final_value": 206000.0},
                        "execution_diagnostics": {"cost": {"fees_total": 100.0}},
                    },
                }
            },
        },
        trader_type="stable",
        artifact_id="challenger",
        fairness_window_qualification={
            "status": "research_current_overlap",
            "can_be_used_for_replace_decision": False,
        },
        replay_report={},
        formal_reference_eval={
            "promotion_metric_scope": "recent_fair25d",
            "evaluation_target_source": "policy_raw_seat_local",
            "promotion_metric_scope_facts": {
                "freshness_status": "ok",
                "preflight_status": "success",
                "latest_mature_trading_day": "2026-10-30",
                "evaluation_window_start": "2026-09-18",
                "training_as_of_date": "2026-09-17",
                "evaluation_end": "2026-10-30",
                "temporal_status": "ok",
                "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
                "trading_day_lag": 0,
                "max_trading_day_lag": 3,
                "selection_policy": "pre_registered_single_candidate",
            },
        },
    )

    assert summary["status"] == "ready"
    assert summary["promotion_metric_scope"] == "recent_fair25d"
    assert summary["promotion_metric_scope_facts"]["freshness_status"] == "ok"
    assert summary["promotion_metric_scope_facts"]["temporal_status"] == "ok"


def test_recent_fair25d_scope_facts_uses_preflight_and_calendar(monkeypatch: pytest.MonkeyPatch) -> None:
    class Calendar:
        def get_trading_dates(self, *, start_date: str, end_date: str) -> list[str]:
            assert (start_date, end_date) == ("2026-10-29", "2026-10-30")
            return ["2026-10-29", "2026-10-30"]

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: Calendar(),
    )
    facts = eval_flow_helpers._build_recent_fair25d_scope_facts(
        metadata={
            "observation_preflight": {
                "status": "success",
                "latest_complete_trade_date": "2026-09-17",
            },
            "recent_fair25d_preflight": {"status": "success"},
            "recent_latest_complete_trade_date": "2026-10-30",
            "as_of_date": "2026-09-17",
        },
        evaluation_window_start="2026-10-29",
        evaluation_end_date="2026-10-29",
        selection_policy="pre_registered_single_candidate",
    )
    assert facts["freshness_status"] == "ok"
    assert facts["preflight_status"] == "success"
    assert facts["freshness_source"] == "recent_fair25d_preflight.latest_complete_trade_date"
    assert facts["evaluation_window_start"] == "2026-10-29"
    assert facts["training_as_of_date"] == "2026-09-17"
    assert facts["trading_day_lag"] == 1
    assert facts["calendar_trading_days"] == ["2026-10-29", "2026-10-30"]


def test_recent_fair25d_scope_facts_normalizes_compact_metadata_dates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Calendar:
        def get_trading_dates(self, *, start_date: str, end_date: str) -> list[str]:
            assert (start_date, end_date) == ("2026-10-29", "2026-10-30")
            return ["2026-10-29", "2026-10-30"]

    monkeypatch.setattr(
        "zservices.trading.calendar_service.get_calendar_service",
        lambda: Calendar(),
    )
    facts = eval_flow_helpers._build_recent_fair25d_scope_facts(
        metadata={
            "recent_fair25d_preflight": {"status": "success"},
            "recent_latest_complete_trade_date": "20261030",
            "as_of_date": "20260917",
        },
        evaluation_window_start="20261029",
        evaluation_end_date="20261029",
        selection_policy="pre_registered_single_candidate",
    )
    assert facts["freshness_status"] == "ok"
    assert facts["latest_mature_trading_day"] == "2026-10-30"
    assert facts["training_as_of_date"] == "2026-09-17"


def test_recent_fair25d_repeat_keeps_seed1_request_window_and_freshness(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from zservices.training.rl_training_runtime_schedule import build_relative_cross_seed_prior

    days = pd.bdate_range(end="2026-04-23", periods=25).strftime("%Y-%m-%d").tolist()
    start, end = days[0], days[-1]
    plan_day = (pd.Timestamp(start) - pd.offsets.BDay()).date().isoformat()
    replay_days = [plan_day, *days]
    calendar_days = list(replay_days)
    cutoff = "2026-04-18"
    facts = _recent_fair25d_facts(cutoff, start, end)
    request = {
        "evaluation_trading_days": days,
        "replay_trading_days": replay_days,
        "replay_preroll_date": plan_day,
        "evaluation_end_date": end,
        "training_as_of_date": cutoff,
        "promotion_metric_scope_facts": facts,
    }
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    summary_facts = {**facts, "training_cutoff": cutoff, "evaluation_start": start}
    outcome = {
        "status": "ready",
        "compare_window_start": start,
        "compare_window_end": end,
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": summary_facts,
    }
    compare = eval_flow_helpers._persist_policy_raw_compare_result(request_path=request_path, outcome=outcome)
    prior = build_relative_cross_seed_prior(
        result={
            "trader_type": "stable", "run_id": "seed1", "artifact_id": "candidate",
            "manifest_path": str(tmp_path / "manifest.json"),
            "promotion_decision": {"incumbent_artifact_id": "incumbent", "policy_raw_compare": compare},
        },
        manifest={"metadata": {
            "as_of_date": cutoff, "seed": 42, "repeat_group_id": "comparison",
            "repeat_index": 1, "repeat_total": 2,
            "candidate_snapshot_path": "fixture.json", "candidate_snapshot_as_of_date": cutoff,
        }},
    )
    metadata = {
        "as_of_date": cutoff,
        "recent_latest_complete_trade_date": "20260430",
        "recent_fair25d_preflight": {"status": "success", "latest_complete_trade_date": "20260430"},
    }

    def calendar(*, as_of_date: str, horizon_days: int) -> list[str]:
        assert as_of_date == end
        assert horizon_days in (25, 26)
        return calendar_days[-horizon_days:]

    monkeypatch.setattr(eval_flow_helpers, "_resolve_formal_reference_trading_days", calendar)
    resolve = eval_flow_helpers._resolve_recent_fair25d_request_window
    window = resolve(metadata=metadata, relative_cross_seed_prior=prior)
    assert window is not None
    assert window.replay_days == tuple(replay_days)
    assert window.scope_facts == facts
    calendar_days[0] = (pd.Timestamp(plan_day) - pd.offsets.BDay()).date().isoformat()
    assert resolve(metadata=metadata, relative_cross_seed_prior=prior) is None
    calendar_days[0] = plan_day
    result_path = tmp_path / "policy_raw_compare_result.json"
    persisted = json.loads(result_path.read_text(encoding="utf-8"))
    assert compare["request_sha256"] == persisted["request_sha256"]
    assert compare["request_path"] == persisted["request_path"]
    assert resolve(
        metadata=metadata,
        relative_cross_seed_prior={"policy_raw_compare": {
            **compare, "promotion_metric_scope_facts": {**summary_facts, "training_as_of_date": "2026-04-17"},
        }},
    ) is None
    assert resolve(
        metadata={**metadata, "evaluation_end_date": "2026-04-30"},
        relative_cross_seed_prior=prior,
    ) is None
    assert resolve(metadata=metadata, relative_cross_seed_prior={}) is None
    request_path.write_text(json.dumps({**request, "evaluation_trading_days": days[1:]}), encoding="utf-8")
    assert resolve(metadata=metadata, relative_cross_seed_prior=prior) is None


def test_recent_fair25d_request_inherits_costs_after_live_config_changes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    from zservices.trading import production_aligned_replay_service as replay

    for name in ("resolve_policy_raw_sidecar_lane_identity", "resolve_policy_raw_sidecar_snapshot_receipt",
                 "resolve_policy_raw_sidecar_risk_snapshot"):
        monkeypatch.setattr(eval_flow_helpers, name, lambda **_kwargs: {})

    def write_request(
        *, sidecar_dir_override: Path, request_filename: str,
        evaluation_cost_model_snapshot: dict[str, object], **_kwargs: object,
    ) -> dict[str, object]:
        path = sidecar_dir_override / request_filename
        payload = {"evaluation_trading_days": days, "evaluation_cost_model_snapshot": evaluation_cost_model_snapshot}
        path.write_text(json.dumps(payload), encoding="utf-8")
        return {"request_path": path.as_posix()}

    monkeypatch.setattr(eval_flow_helpers, "_build_formal_reference_eval_sidecar_contract", write_request)
    days = _fair25_days("2026-06-22")
    shared = _require_mapping(_paired_execution_evidence()["shared_execution_condition_identity"])
    expected = {"commission": shared["commission"], "slippage": shared["slippage"], "model_id": shared["cost_model_id"]}
    active_cost = dict(expected)
    monkeypatch.setattr(replay, "build_cost_model_snapshot", lambda _config: dict(active_cost))

    def build(name: str, prior: dict[str, object] | None = None) -> dict[str, object]:
        return _build_policy_raw_compare_sidecar_contract(
            run_dir=tmp_path / name, run_id=name, trader_type="trend", as_of_date=days[-1],
            artifact_id=name, challenger_compare_summary={}, challenger_compare_score=0.0,
            promotion_decision={}, compatibility_signature={}, fair25d_trading_days=days,
            promotion_metric_scope="recent_fair25d", relative_cross_seed_prior=prior,
        )

    def costs(result: dict[str, object]) -> object:
        return json.loads(Path(str(result["request_path"])).read_text())["evaluation_cost_model_snapshot"]

    assert costs(build("seed1")) == expected
    active_cost["commission"] = 0.002
    assert costs(build("seed1")) == expected
    prior = {"policy_raw_compare": {"shared_execution_condition_identity": shared}}
    assert costs(build("seed2", prior)) == expected
    conflict = tmp_path / "seed2" / "policy_raw_compare" / "policy_raw_compare_request.json"
    payload = json.loads(conflict.read_text())
    payload["evaluation_cost_model_snapshot"] = active_cost
    conflict.write_text(json.dumps(payload), encoding="utf-8")
    previous = conflict.read_bytes()
    assert build("seed2", prior)["reason"] == "policy_raw_existing_cost_model_snapshot_mismatch"
    assert conflict.read_bytes() == previous


def test_existing_recent_fair25d_request_is_not_rewritten_with_a_new_window(tmp_path: Path) -> None:
    sidecar_path = tmp_path / "policy_raw_compare"
    sidecar_path.mkdir()
    request_path = sidecar_path / "policy_raw_compare_request.json"
    original = b'{"evaluation_trading_days":["2026-04-17"],"promotion_metric_scope_facts":{}}'
    request_path.write_bytes(original)

    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=tmp_path, run_id="existing", trader_type="stable", as_of_date="2026-04-18",
        artifact_id="candidate", challenger_compare_summary={}, challenger_compare_score=0.0,
        promotion_decision={}, compatibility_signature={}, fair25d_trading_days=["2026-04-23"],
        promotion_metric_scope="recent_fair25d", promotion_metric_scope_facts={},
    )

    assert result["reason"] == "policy_raw_recent_window_changed_recheck_required"
    assert request_path.read_bytes() == original


@pytest.mark.parametrize("case, expected", [
    ("fit_before", "ok"), ("fit_equal", "ok"),
    ("future", "fit_after_training_cutoff"),
    ("missing_end", "unavailable"), ("missing_start", "unavailable"),
    ("missing_artifact", "unavailable"), ("missing_model", "unavailable"),
    ("default", "ok"), ("default_wrong_values", "unavailable"),
    ("raw7", "unused"), ("disabled", "unused"), ("legacy", "legacy_unproven"),
    ("contract_enabled_top_disabled", "fit_after_training_cutoff"),
    ("contract_disabled_top_enabled", "unused"),
    ("contract_raw7", "unused"), ("effective_disabled", "unused"),
    ("contract_enabled_effective_disabled", "fit_after_training_cutoff"),
])
def test_sector_calibration_fit_cutoff_qualifies_temporal_oos(case, expected):
    node = {
        "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
        "ready": True, "model_version_id": "sector-model", "artifact_path": "sector-model/manifest.json",
        "data_start_date": "2026-01-01", "data_end_date": "2026-07-24",
        "created_at_utc": "2026-08-01T00:00:00Z",
        "calibration": {"heat_strength_high": 0.3, "heat_strength_low": -0.2},
    }
    metadata = {"enable_sector_features": True, "sector_features": {"calibration": node}}
    if case == "fit_before":
        node["data_end_date"] = "2026-07-23"
    elif case in {"future", "raw7", "disabled"}:
        node["data_end_date"] = "2026-07-25"
        if case == "raw7":
            metadata["enable_sector_raw_facts"] = True
        elif case == "disabled":
            metadata["enable_sector_features"] = False
    elif case.startswith("missing_"):
        node.pop({"missing_end": "data_end_date", "missing_start": "data_start_date", "missing_artifact": "artifact_path", "missing_model": "model_version_id"}[case])
    elif case in {"default", "default_wrong_values"}:
        node.clear()
        node.update({
            "binding_version": RL_SECTOR_CALIBRATION_BINDING_VERSION,
            "ready": False, "calibration": {
                "heat_strength_high": 0.2 if case == "default" else 0.3, "heat_strength_low": -0.2,
            },
        })
    elif case == "legacy":
        node.pop("binding_version")
    elif case in {
        "contract_enabled_top_disabled", "contract_disabled_top_enabled", "contract_raw7",
        "effective_disabled", "contract_enabled_effective_disabled",
    }:
        node["data_end_date"] = "2026-07-25"
        if case == "contract_enabled_top_disabled":
            metadata["enable_sector_features"] = False
            metadata["observation_contract"] = {"enable_sector_features": True}
        elif case == "contract_disabled_top_enabled":
            metadata["observation_contract"] = {"enable_sector_features": False}
        elif case == "contract_raw7":
            metadata["observation_contract"] = {"enable_sector_features": True, "enable_sector_raw_facts": True}
        elif case == "effective_disabled":
            metadata["observation_profile_effective_switches"] = {"enable_sector_features": False}
        else:
            metadata["observation_profile_effective_switches"] = {"enable_sector_features": False}
            metadata["observation_contract"] = {"enable_sector_features": True}
    status = _resolve_sector_calibration_temporal_status(metadata=metadata, training_as_of_date="2026-07-24")
    assert status == expected
    qualification = _apply_temporal_oos_qualification(
        fairness_window_qualification={"status": "ok", "can_be_used_for_replace_decision": True, "required_for_replace_decision": True},
        challenger_training_as_of_date="2026-07-24",
        compare_window_start="2026-07-27", compare_window_end="2026-07-31",
        sector_calibration_status=status,
    )
    if expected in {"ok", "unused", "legacy_unproven"}:
        assert qualification["temporal_oos_status"] == "ok"
        assert qualification["can_be_used_for_replace_decision"] is True
        if case == "legacy":
            assert status != "ok"  # No claim that the legacy calibration itself has PIT proof.
    else:
        assert qualification["temporal_oos_status"] == "unavailable"
        assert qualification["can_be_used_for_replace_decision"] is False
        assert qualification["reason"] == f"sector_calibration_{expected}"


def test_formal_reference_compare_summary_keeps_missing_win_metrics_unknown() -> None:
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload={
            "results": {
                "explorer__25": {
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {"status": "ok"},
                    "candidate": {
                        "metrics": {
                            "total_return": 0.12,
                            "max_drawdown": -0.05,
                            "sharpe_ratio": 1.2,
                            "final_value": 112000.0,
                        },
                        "execution_diagnostics": {"cost": {"fees_total": 120.0}},
                    },
                }
            }
        },
        trader_type="explorer",
        artifact_id="demo_artifact",
        fairness_window_qualification={"can_be_used_for_replace_decision": True},
        replay_report={"results": {}},
        formal_reference_eval={"status": "executed"},
    )

    assert summary["profit_factor_mean"] is None
    assert summary["win_rate_mean"] is None
    assert summary["positive_day_rate_mean"] is None
    assert summary["trade_win_rate_mean"] is None


def test_formal_reference_compare_summary_fails_closed_when_effective_evidence_is_insufficient() -> None:
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload={
            "results": {
                "trend__25": {
                    "horizon": 25,
                    "plan_coverage_ratio": 1.0,
                    "effective_25d_evidence": {
                        "status": "insufficient",
                        "reason": "insufficient_effective_25d_evidence",
                    },
                    "candidate": {
                        "metrics": {
                            "success": False,
                            "reason": "insufficient_effective_25d_evidence",
                        },
                    },
                }
            }
        },
        trader_type="trend",
        artifact_id="candidate_artifact",
        fairness_window_qualification={
            "status": "ok",
            "can_be_used_for_replace_decision": True,
            "required_for_replace_decision": True,
        },
        replay_report={"results": {"effective_plan_root": "runtime_data/generated/demo/abc"}},
        formal_reference_eval={"status": "executed"},
    )

    assert summary["status"] == "degraded"
    assert summary["quality_gate_passed"] is False
    assert summary["evidence_gate_passed"] is False
    assert summary["effective_25d_evidence_status"] == "insufficient"


def test_formal_current_compare_summary_can_drive_promote_decision() -> None:
    challenger_summary = {
        "trader_type": "explorer",
        "artifact_id": "challenger_artifact",
        "status": "ready",
        "quality_gate_passed": True,
        "evidence_gate_passed": True,
        "profitability_mean": 0.12134106300000025,
        "profitability_after_fee": 0.12134106300000025,
        "profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "profit_factor_mean": 1.8152329923215575,
        "risk_adjusted_return_mean": 3.778311870335785,
        "max_drawdown_mean": -0.05376432336220123,
        "win_rate_mean": 0.5833333333333334,
        "positive_day_rate_mean": 0.5833333333333334,
        "trade_win_rate_mean": 0.5833333333333334,
        "turnover_cost_ratio": 0.0,
        "turnover_cost_ratio_source": "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value",
        "recent_horizon_window_days": 25,
        "recent_profitability_mean": 0.12134106300000025,
        "recent_profitability_after_fee": 0.12134106300000025,
        "recent_profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
        "recent_compare_status": "ready",
        "trader_window_band_eval_summaries": {
            "band_20d": {
                "status": "ready",
                "window_days": 20,
                "min_window_days": 18,
                "max_window_days": 22,
                "member_window_days": [18, 19, 20, 21, 22],
                "profitability_after_fee": 0.1036183367233956,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
            "band_10d": {
                "status": "ready",
                "window_days": 10,
                "min_window_days": 8,
                "max_window_days": 12,
                "member_window_days": [8, 9, 10, 11, 12],
                "profitability_after_fee": 0.12134106300000025,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
            "band_60d": {
                "status": "ready",
                "window_days": 60,
                "min_window_days": 55,
                "max_window_days": 65,
                "member_window_days": [55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65],
                "profitability_after_fee": 0.12134106300000025,
                "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                "risk_adjusted_return_mean": 3.778311870335785,
                "max_drawdown_mean": -0.05376432336220123,
                "win_rate_mean": 0.5833333333333334,
                "trade_win_rate_mean": 0.5833333333333334,
                "turnover_cost_ratio": 0.0,
            },
        },
    }
    incumbent_candidate = {
        "artifact_id": "incumbent_artifact",
        "manifest_path": "/app/runtime_data/training_runs/incumbent/manifest.json",
        "summary": {
            "trader_type": "explorer",
            "artifact_id": "incumbent_artifact",
            "status": "ready",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "profitability_mean": 0.09925318200000044,
            "profitability_after_fee": 0.09925318200000044,
            "profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
            "profit_factor_mean": 1.6400201370531429,
            "risk_adjusted_return_mean": 3.0974160563868285,
            "max_drawdown_mean": -0.06077674614910477,
            "win_rate_mean": 0.5,
            "positive_day_rate_mean": 0.5,
            "trade_win_rate_mean": 0.5,
            "turnover_cost_ratio": 0.0,
            "turnover_cost_ratio_source": "offline_eval.candidate.execution_diagnostics.cost.fees_total/final_value",
            "recent_horizon_window_days": 25,
            "recent_profitability_mean": 0.09925318200000044,
            "recent_profitability_after_fee": 0.09925318200000044,
            "recent_profitability_after_fee_source": "offline_eval.candidate.metrics.total_return",
            "recent_compare_status": "ready",
            "trader_window_band_eval_summaries": {
                "band_20d": {
                    "status": "ready",
                    "window_days": 20,
                    "min_window_days": 18,
                    "max_window_days": 22,
                    "member_window_days": [18, 19, 20, 21, 22],
                    "profitability_after_fee": 0.07732089552153454,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
                "band_10d": {
                    "status": "ready",
                    "window_days": 10,
                    "min_window_days": 8,
                    "max_window_days": 12,
                    "member_window_days": [8, 9, 10, 11, 12],
                    "profitability_after_fee": 0.09925318200000044,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
                "band_60d": {
                    "status": "ready",
                    "window_days": 60,
                    "min_window_days": 55,
                    "max_window_days": 65,
                    "member_window_days": [55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65],
                    "profitability_after_fee": 0.09925318200000044,
                    "profitability_after_fee_source": "offline_eval.candidate.current_fair_window",
                    "risk_adjusted_return_mean": 3.0974160563868285,
                    "max_drawdown_mean": -0.06077674614910477,
                    "win_rate_mean": 0.5,
                    "trade_win_rate_mean": 0.5,
                    "turnover_cost_ratio": 0.0,
                },
            },
        },
        "compare_score": None,
    }
    compare_cfg = {
        "weights": {
            "profitability": 0.55,
            "risk_adjusted_return": 0.15,
            "max_drawdown": 0.1,
            "win_rate": 0.05,
            "trade_win_rate": 0.1,
            "turnover_cost": 0.05,
        },
        "min_improvement_threshold": 0.004,
        "max_drawdown_degrade_tolerance": 0.05,
        "turnover_cost_degrade_tolerance": 0.004,
    }

    decision = _evaluate_promotion_decision(
        challenger_artifact_id="challenger_artifact",
        challenger_summary=challenger_summary,
        incumbent_candidate=incumbent_candidate,
        compare_cfg=compare_cfg,
        training_release_lane="formal_challenger",
        release_gate_version="unified_champion_replace_gate_v1",
    )

    assert str(decision.get("decision") or "") == "promote"
    assert bool(decision.get("promoted")) is True
    assert str(decision.get("reason") or "") == "model_gate_passed"
    assert str(decision.get("training_release_lane") or "") == "formal_challenger"
    assert _require_float(decision.get("model_gate_score")) > _require_float(
        decision.get("model_gate_incumbent_score")
    )


@pytest.mark.parametrize("risk_case", ["normal", "missing", "both_missing", "changed", "training_missing", "training_both_missing", "training_changed", "training_bad_hash", "policy_missing", "policy_both_missing", "policy_changed", "policy_bad_hash", "evaluation_policy_missing", "evaluation_policy_both_missing", "evaluation_policy_changed", "evaluation_policy_bad_hash", "execution_missing", "execution_prior_missing", "execution_both_missing", "execution_bad_hash", "execution_prior_bad_hash", "execution_both_bad_hash", "execution_changed"])
def test_registry_write_gate_allows_formal_recent_fair25d_winner(risk_case) -> None:
    challenger_summary = {
        "status": "ready",
        "promotion_metric_scope": "recent_fair25d",
        "trader_type": "explorer",
        "artifact_id": "challenger_artifact",
        "recent_profitability_after_fee": 0.1213,
        "policy_raw_compare": {
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "recent_fair25d",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
            "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
            "compare_summary": _policy_raw_temporal_summary(
                "2026-06-20", "2026-06-22", "2026-07-24", promotion_metric_scope="recent_fair25d"
            ),
            "promotion_metric_scope_facts": _recent_fair25d_facts(
                "2026-06-20", "2026-06-22", "2026-07-24"
            ),
            "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
            "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
            "rolling_research_account_evidence": _continuous_account_evidence(),
        },
        "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-20",
                    "compare_window_start": "2026-06-22",
                    "compare_window_end": "2026-07-24",
                    "can_be_used_for_replace_decision": True,
                },
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
            "policy_raw_execution_evidence": {"status": "executed"},
        }
    policy_raw_compare = challenger_summary["policy_raw_compare"]
    assert isinstance(policy_raw_compare, dict)
    compare_summary = policy_raw_compare["compare_summary"]
    assert isinstance(compare_summary, dict)
    policy_raw_evidence = compare_summary["policy_raw_execution_evidence"]
    assert isinstance(policy_raw_evidence, dict)
    challenger_fairness = policy_raw_evidence["replay_window_coverage_facts"]
    assert isinstance(challenger_fairness, dict)
    policy_raw_compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
        challenger_fairness=challenger_fairness,
        incumbent_fairness={"can_be_used_for_replace_decision": True},
        promotion_metric_scope="recent_fair25d",
        recent_fair25d_status="ok",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )
    promotion_decision = {
        "decision": "promote",
        "promoted": True,
        "reason": "model_gate_passed",
        "cross_seed_confirmation_required": True,
        "cross_seed_promotion_final": True,
        "cross_seed_prior_run_id": "seed1-run",
    }
    runtime_metadata = {
        "training_release_lane": "formal_challenger",
        "prepared_training_data_identity": _prepared_training_identity(),
        "training_policy_config_snapshot": _training_policy_snapshot(),
        "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
        "request_purpose": "formal_challenger",
        "as_of_date": "2026-06-20",
        "compare_baseline_run_id": "rl_explorer_20260629_150337_40609",
        "compare_baseline_artifact_id": "trader_rl_explorer_2026-06-26_rl_explorer_20260629_150337_40609",
        "compare_baseline_manifest_path": "/app/runtime_data/training_runs/rl_explorer_20260629_150337_40609/manifest.json",
        "compare_baseline_as_of_date": "2026-06-26",
        "compare_baseline_source": "formal_current_fairness_replay",
        "relative_cross_seed_prior": {"identity": {"as_of_date": "2026-06-20", "selection_identity": {
            "prepared_training_data_identity": _prepared_training_identity(),
            "training_policy_config_snapshot": _training_policy_snapshot(),
            "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
        }}, "policy_raw_compare": {
            "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
            "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
            "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "promotion_metric_scope": "recent_fair25d",
                "promotion_metric_scope_facts": _recent_fair25d_facts(
                    "2026-06-20", "2026-06-22", "2026-07-24"
                ),
                "compare_summary": _policy_raw_temporal_summary(
                    "2026-06-20", "2026-06-22", "2026-07-24", promotion_metric_scope="recent_fair25d"
                ),
            "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
        }},
    }
    prior_compare = runtime_metadata["relative_cross_seed_prior"]["policy_raw_compare"]
    assert isinstance(prior_compare, dict)
    prior_compare_summary = prior_compare["compare_summary"]
    assert isinstance(prior_compare_summary, dict)
    prior_policy_raw_evidence = prior_compare_summary["policy_raw_execution_evidence"]
    assert isinstance(prior_policy_raw_evidence, dict)
    prior_fairness = prior_policy_raw_evidence["replay_window_coverage_facts"]
    assert isinstance(prior_fairness, dict)
    prior_compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
        challenger_fairness=prior_fairness,
        incumbent_fairness={"can_be_used_for_replace_decision": True},
        promotion_metric_scope="recent_fair25d",
        recent_fair25d_status="ok",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )

    if risk_case.startswith("execution_"):
        current_identity = _prepared_training_identity(suspended=risk_case == "execution_changed")
        if risk_case.endswith("missing"):
            current_identity.pop("execution_facts")
        elif risk_case.endswith("bad_hash"):
            execution_facts = current_identity["execution_facts"]
            assert isinstance(execution_facts, dict)
            execution_facts["sha256"] = "g" * 64
        if not risk_case.startswith("execution_prior_"):
            runtime_metadata["prepared_training_data_identity"] = current_identity
        if risk_case.startswith(("execution_both_", "execution_prior_")):
            runtime_metadata["relative_cross_seed_prior"]["identity"]["selection_identity"]["prepared_training_data_identity"] = json.loads(json.dumps(current_identity))
    elif risk_case.startswith("evaluation_policy_"):
        identity = challenger_summary["policy_raw_compare"]["shared_execution_condition_identity"]
        field = "evaluation_policy_config_snapshot"
        if risk_case in {"evaluation_policy_missing", "evaluation_policy_both_missing"}:
            identity.pop(field)
        elif risk_case == "evaluation_policy_changed":
            identity[field]["config"]["stop_loss_policy"]["enabled"] = False
            identity[field]["config_sha256"] = _execution_condition_digest(identity[field]["config"])
        else:
            identity[field]["config_sha256"] = "0" * 64
        identity["content_digest"] = _execution_condition_digest({key: value for key, value in identity.items()
                                                                 if key not in {"status", "reasons", "content_digest", "facts_only"}})
        if risk_case == "evaluation_policy_both_missing":
            runtime_metadata["relative_cross_seed_prior"]["policy_raw_compare"]["shared_execution_condition_identity"] = identity
    elif risk_case.startswith("policy_"):
        snapshot = runtime_metadata["training_policy_config_snapshot"]
        if risk_case in {"policy_missing", "policy_both_missing"}:
            runtime_metadata.pop("training_policy_config_snapshot")
            if risk_case == "policy_both_missing":
                runtime_metadata["relative_cross_seed_prior"]["identity"]["selection_identity"].pop("training_policy_config_snapshot")
        elif risk_case == "policy_changed":
            snapshot["config"]["stop_loss_policy"]["enabled"] = False
            snapshot["config_sha256"] = _execution_condition_digest(snapshot["config"])
        else:
            snapshot["config_sha256"] = "0" * 64
    elif risk_case.startswith("training_"):
        snapshot = runtime_metadata["training_risk_config_snapshot"]
        if risk_case in {"training_missing", "training_both_missing"}:
            runtime_metadata.pop("training_risk_config_snapshot")
            if risk_case == "training_both_missing":
                runtime_metadata["relative_cross_seed_prior"]["identity"]["selection_identity"].pop("training_risk_config_snapshot")
        elif risk_case == "training_changed":
            snapshot["config"]["max_position_size"] = 0.2
            snapshot["config_sha256"] = _execution_condition_digest(snapshot["config"])
        else:
            snapshot["config_sha256"] = "0" * 64
    elif risk_case != "normal":
        identity = challenger_summary["policy_raw_compare"]["shared_execution_condition_identity"]
        if risk_case in {"missing", "both_missing"}:
            identity.pop("evaluation_risk_config_snapshot")
        else:
            snapshot = identity["evaluation_risk_config_snapshot"]
            snapshot["config"]["max_position_size"] = 0.2
            snapshot["config_sha256"] = _execution_condition_digest(snapshot["config"])
        identity["content_digest"] = _execution_condition_digest({key: value for key, value in identity.items()
                                                                 if key not in {"status", "reasons", "content_digest", "facts_only"}})
        if risk_case == "both_missing":
            runtime_metadata["relative_cross_seed_prior"]["policy_raw_compare"]["shared_execution_condition_identity"] = identity
    gate = _evaluate_registry_write_gate(
        promotion_decision=promotion_decision,
        challenger_summary=challenger_summary,
        runtime_metadata=runtime_metadata,
    )

    if risk_case != "normal":
        assert gate["allowed"] is False
        if risk_case.startswith("execution_"):
            expected_reason = ("formal_repeat_training_execution_facts_mismatch" if risk_case == "execution_changed"
                               else "training_tradability_identity_missing_or_invalid")
            assert gate["reason"] == expected_reason
            return
        expected = (
            "training_policy_snapshot" if risk_case.startswith("policy_") else
            "training_risk_snapshot" if risk_case.startswith("training_") else "execution_condition"
        )
        assert expected in gate["reason"]
        return
    assert bool(gate.get("allowed")) is True
    assert str(gate.get("status") or "") == "allowed"
    assert str(gate.get("reason") or "") == "promotion_and_compare_summary_ready"
    assert str(gate.get("training_release_lane") or "") == "formal_challenger"
    assert bool(gate.get("diagnostic_only")) is False


@pytest.mark.parametrize("case", [
    "oos", "overlap", "recent_overlap", "missing", "bad_dates", "derived_only", "retry_recovery",
    "wrong_training_cutoff", "missing_actual_cutoff", "wrong_actual_start", "wrong_actual_end", "conflicting_qualification",
    "selector_rejected", "outer_permission_missing", "outer_permission_string", "incumbent_selector_rejected",
])
def test_policy_raw_temporal_evidence_reaches_registry_gate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from copy import deepcopy

    start, end = "2026-06-22", "2026-07-24"
    cutoff = start if case in {"overlap", "recent_overlap"} else "" if case == "missing" else "2026-06-19"
    from zservices.trading.production_aligned_replay_service import (
        _apply_selector_temporal_qualification,
        _build_replay_window_coverage_facts,
    )
    from zservices.training.rl_training_runtime_schedule import primary_policy_raw_repeat_preliminary_passed

    if case == "recent_overlap":
        monkeypatch.setattr(
            "zservices.market_env.daily_facts_runtime.resolve_market_env_model_context",
            lambda _version: {
                "status": "ready",
                "model_training_sample_end_date": "2026-06-17",
                "model_created_at": "2026-06-17T08:00:00+08:00",
            },
        )
        replay_coverage = _build_replay_window_coverage_facts(
            alignment_mode="formal-current",
            window_sampling="latest_only",
            horizons=[25],
            coverage_after={
                "trading_days_expected": 26,
                "trading_days_complete_for_all_traders": 26,
                "missing_days_union_count": 0,
            },
        )
    else:
        replay_coverage = {"status": "ok", "required_for_replace_decision": True,
                           "can_be_used_for_replace_decision": True}

    base_fairness = _apply_selector_temporal_qualification(
        qualification=replay_coverage,
        selector_identity={"historical_override_only": case == "selector_rejected"},
    )
    fairness = _apply_temporal_oos_qualification(
        fairness_window_qualification=base_fairness,
        challenger_training_as_of_date=cutoff,
        compare_window_start="2026-07-25" if case == "bad_dates" else start,
        compare_window_end=end,
    )
    if case == "outer_permission_missing":
        fairness.pop("can_be_used_for_replace_decision")
    elif case == "outer_permission_string":
        fairness["can_be_used_for_replace_decision"] = "false"
    temporal = deepcopy(fairness["temporal_oos_qualification"])
    offline = {"results": {"trend__25": {
        "window_start": start, "window_end": end, "horizon": 25, "plan_coverage_ratio": 1.0,
        "effective_25d_evidence": {"status": "ok"},
        "candidate": {
            "replay_mode": eval_flow_helpers.POLICY_RAW_ORDER_REPLAY_MODE,
            "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
            "metrics": {"total_return": 0.04, "final_value": 52000.0, "trade_count": 10},
            "execution_diagnostics": {"cost": {"fees_total": 100.0}},
        },
    }}}
    summary = _build_formal_reference_compare_summary(
        offline_eval_payload=offline, trader_type="trend", artifact_id="challenger",
        fairness_window_qualification=fairness, replay_report={"results": {}},
        formal_reference_eval={"status": "executed", "evaluation_target_source": "policy_raw_seat_local",
                               "actual_execution_alignment": {
                                   "status": "ok", "checked_execution_day_count": 25,
                                   "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                               },
                               "bound_market_env": _paired_bound_market_env_identity()["challenger"],
                               "sector_calibration": _paired_sector_calibration_identity()["challenger"],
                               "replay_window_coverage_facts": deepcopy(fairness)},
    )
    if case in {"oos", "retry_recovery", "recent_overlap"}:
        recent_facts = _recent_fair25d_facts(cutoff, start, end)
        summary["promotion_metric_scope"] = "recent_fair25d"
        summary["promotion_metric_scope_facts"] = recent_facts
        formal_reference = summary.get("formal_reference_eval")
        if isinstance(formal_reference, dict):
            formal_reference["promotion_metric_scope"] = "recent_fair25d"
            formal_reference["promotion_metric_scope_facts"] = recent_facts
    if case in {"selector_rejected", "outer_permission_missing", "outer_permission_string"}:
        assert summary["status"] == "degraded"
        assert summary["promotion_metric_scope"] == "unavailable"
    if case == "derived_only":
        # A copied display label must never replace the original qualification.
        summary["formal_reference_eval"] = {"status": "executed"}
        summary["temporal_overlap_diagnostic"] = temporal
    incumbent_summary = deepcopy(summary)
    incumbent_summary["profitability_after_fee"] = 0.01
    if case != "derived_only":
        incumbent_summary["formal_reference_eval"]["bound_market_env"] = _paired_bound_market_env_identity()["incumbent"]
        incumbent_summary["formal_reference_eval"]["sector_calibration"] = _paired_sector_calibration_identity()["incumbent"]
    if case == "recent_overlap":
        incumbent_summary["formal_reference_eval"]["replay_window_coverage_facts"] = _apply_temporal_oos_qualification(
            fairness_window_qualification=base_fairness,
            challenger_training_as_of_date="2026-06-19",
            compare_window_start=start,
            compare_window_end=end,
        )
    if case == "incumbent_selector_rejected":
        incumbent_summary["formal_reference_eval"]["replay_window_coverage_facts"] = _apply_selector_temporal_qualification(
            qualification=deepcopy(fairness), selector_identity={"historical_override_only": True},
        )
    paired = _paired_execution_evidence()["shared_execution_condition_identity"]
    if case == "recent_overlap":
        execution_days = pd.bdate_range(start, end).strftime("%Y-%m-%d").tolist()
        plan_days = ["2026-06-18", *execution_days[:-1]]
        assert len(execution_days) == len(paired["transition_market_identities"]) == 25
        for row, plan_day, execution_day in zip(
            paired["transition_market_identities"], plan_days, execution_days, strict=True,
        ):
            row.update(plan_date=plan_day, execution_date=execution_day)
        paired["content_digest"] = _execution_condition_digest({
            key: value for key, value in paired.items()
            if key not in {"status", "reasons", "content_digest", "facts_only"}
        })
    request_path = tmp_path / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps({"evaluation_target_source": "policy_raw_seat_local"}), encoding="utf-8")
    outcome = {
        "status": "executed", "compare_window_start": start, "compare_window_end": end,
        "selector_snapshot_content_digest": "frozen-selector",
        "account_seed_content_digest": "frozen-account",
        "compare_summary": summary,
        "incumbent_compare_candidate": {"artifact_id": "incumbent", "summary": incumbent_summary},
        "paired_input_digest_validation": {
            "status": "ok", "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            "shared_execution_condition_identity": paired, "evaluation_snapshot_input_receipt": _snapshot_input_receipt(end),
        },
        "paired_rolling_account_validation": _continuous_account_evidence(),
    }
    failures_remaining = 2 if case == "retry_recovery" else 0

    def replay_outcome(**_kwargs):
        nonlocal failures_remaining
        if failures_remaining:
            failures_remaining -= 1
            return {"status": "error", "reason": "isolated_replay_failed"}
        return deepcopy(outcome)

    monkeypatch.setattr(eval_flow_helpers, "_execute_formal_reference_eval_sidecar_impl", replay_outcome)
    runtime_metadata = {
        "training_release_lane": "formal_challenger", "as_of_date": cutoff,
        "prepared_training_data_identity": _prepared_training_identity(),
        "training_risk_config_snapshot": paired["evaluation_risk_config_snapshot"],
        "training_policy_config_snapshot": _training_policy_snapshot(),
        "relative_cross_seed_prior": {
            "identity": {"as_of_date": cutoff, "selection_identity": {
                "prepared_training_data_identity": _prepared_training_identity(),
                "training_risk_config_snapshot": paired["evaluation_risk_config_snapshot"],
                "training_policy_config_snapshot": _training_policy_snapshot(),
            }},
            "policy_raw_compare": {
                "compare_summary": {"policy_raw_execution_evidence": {
                    "actual_execution_alignment": {
                        "status": "ok", "checked_execution_day_count": 25,
                        "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
                    },
                    "replay_window_coverage_facts": deepcopy(fairness),
                }},
                "shared_execution_condition_identity": paired, "evaluation_snapshot_input_receipt": _snapshot_input_receipt(end),
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "compare_window_start": start, "compare_window_end": end,
            },
        },
    }
    if case in {"oos", "retry_recovery", "recent_overlap"}:
        prior_compare = runtime_metadata["relative_cross_seed_prior"]["policy_raw_compare"]
        prior_compare["promotion_metric_scope"] = "recent_fair25d"
        prior_compare["promotion_metric_scope_facts"] = _recent_fair25d_facts(cutoff, start, end)
        prior_compare["policy_raw_fairness_qualification"] = {
            "status": "ok",
            "can_be_used_for_model_promotion": True,
            "can_be_used_for_replace_decision": True,
            "promotion_metric_scope": "recent_fair25d",
            "recent_fair25d_status": "ok",
            "temporal_oos_qualification": deepcopy(temporal),
            "challenger_fairness_window_qualification": deepcopy(fairness),
            "incumbent_fairness_window_qualification": {
                "status": "ok",
                "can_be_used_for_replace_decision": True,
            },
        }
        prior_compare_summary = prior_compare["compare_summary"]
        prior_compare_summary["promotion_metric_scope"] = "recent_fair25d"
        prior_compare_summary["promotion_metric_scope_facts"] = _recent_fair25d_facts(cutoff, start, end)
        if case == "recent_overlap":
            prior_compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
                challenger_fairness={**fairness, "facts_source": "replay_window_coverage_facts"},
                incumbent_fairness=incumbent_summary["formal_reference_eval"]["replay_window_coverage_facts"],
                promotion_metric_scope="recent_fair25d",
                recent_fair25d_status="ok",
                recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
            )
    attempts = 4 if case == "retry_recovery" else 2
    if case == "wrong_training_cutoff":
        runtime_metadata["as_of_date"] = "2026-07-27"
    elif case == "missing_actual_cutoff":
        runtime_metadata.pop("as_of_date")
    elif case == "conflicting_qualification":
        summary["temporal_oos_qualification"] = {
            **temporal, "status": "unavailable", "can_be_used_for_replace_decision": False,
        }
    if case == "wrong_actual_start":
        outcome["compare_window_start"] = "2026-06-23"
    elif case == "wrong_actual_end":
        outcome["compare_window_end"] = "2026-07-23"
    for attempt in range(attempts):
        raw = _execute_policy_raw_compare_sidecar(
            runtime_dir=tmp_path, request_path=request_path, trader_type="trend", artifact_id="challenger",
        )
        actual_summary = dict(raw.get("compare_summary") or {})
        if case == "derived_only":
            actual_summary["temporal_overlap_diagnostic"] = deepcopy(temporal)
        actual_summary["policy_raw_compare"] = raw
        gate = _evaluate_registry_write_gate(
            promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                                "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                                "cross_seed_prior_run_id": "seed1"},
            challenger_summary=actual_summary, runtime_metadata=runtime_metadata,
        )
        expected_allowed = case in {"oos", "recent_overlap"} or case == "retry_recovery" and attempt >= 2
        assert gate["allowed"] is expected_allowed, gate
        if case in {"selector_rejected", "outer_permission_missing", "outer_permission_string", "incumbent_selector_rejected"}:
            assert raw["status"] == "ready"
            assert raw["policy_raw_fairness_qualification"]["can_be_used_for_model_promotion"] is False
            assert gate["reason"] == "policy_raw_qualification_not_ready"
        persisted = json.loads((tmp_path / "policy_raw_compare_result.json").read_text(encoding="utf-8"))
        if "compare_summary" in raw:
            assert persisted["compare_summary"] == raw["compare_summary"]
            restored_summary = dict(persisted["compare_summary"])
            if case == "derived_only":
                restored_summary["temporal_overlap_diagnostic"] = deepcopy(temporal)
            restored_summary["policy_raw_compare"] = persisted
            if case == "recent_overlap":
                manifest = tmp_path / "seed1_manifest.json"
                manifest.write_text(json.dumps({"as_of_date": cutoff, "metadata": {"as_of_date": cutoff}}), encoding="utf-8")
                seed1 = {
                    "success": True,
                    "manifest_path": str(manifest),
                    "promotion_decision": {"policy_raw_compare": persisted},
                }
                from zservices.training.rl_training_runtime_schedule import extract_policy_raw_consensus_identity
                assert primary_policy_raw_repeat_preliminary_passed(result=seed1), extract_policy_raw_consensus_identity(persisted)
                legacy_compare = deepcopy(persisted)
                alignment = legacy_compare["compare_summary"]["policy_raw_execution_evidence"]["actual_execution_alignment"]
                alignment["execution_identity_scopes"] = ["named_seat_execution_input_sha256_v1"]
                assert extract_policy_raw_consensus_identity(legacy_compare)["execution_identity_scopes"] == [
                    "named_seat_execution_input_sha256_v1",
                ]
                assert not primary_policy_raw_repeat_preliminary_passed(result={
                    **seed1, "promotion_decision": {"policy_raw_compare": legacy_compare},
                })
                assert not primary_policy_raw_repeat_preliminary_passed(result={
                    **seed1, "promotion_decision": {"policy_raw_compare": {
                        **persisted, "selector_snapshot_content_digest": "",
                    }},
                })
            assert _evaluate_registry_write_gate(
                promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins",
                                    "cross_seed_confirmation_required": True, "cross_seed_promotion_final": True,
                                    "cross_seed_prior_run_id": "seed1"},
                challenger_summary=restored_summary, runtime_metadata=runtime_metadata,
            ) == gate
            if case == "recent_overlap":
                for cost_field in ("commission", "slippage"):
                    bad_metadata = deepcopy(runtime_metadata)
                    bad_prior = bad_metadata["relative_cross_seed_prior"]["policy_raw_compare"]
                    bad_pair = bad_prior["shared_execution_condition_identity"]
                    bad_pair[cost_field] += 0.001
                    bad_pair["content_digest"] = _execution_condition_digest({
                        key: value for key, value in bad_pair.items()
                        if key not in {"status", "reasons", "content_digest", "facts_only"}
                    })
                    refused = _evaluate_registry_write_gate(
                        promotion_decision={
                            "promoted": True,
                            "reason": "policy_raw_challenger_wins",
                            "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": True,
                            "cross_seed_prior_run_id": "seed1",
                        },
                        challenger_summary=restored_summary,
                        runtime_metadata=bad_metadata,
                    )
                    assert refused["allowed"] is False, refused
                    assert refused["reason"] == "formal_challenger_execution_condition_identity_mismatch", refused
        else:
            assert persisted["status"] == "error"
        if expected_allowed:
            evidence = actual_summary["policy_raw_execution_evidence"]
            assert evidence["replay_window_coverage_facts"]["temporal_oos_qualification"] == temporal
            incumbent_evidence = raw["incumbent_compare_candidate"]["summary"]["policy_raw_execution_evidence"]
            assert incumbent_evidence["replay_window_coverage_facts"] == (
                incumbent_summary["formal_reference_eval"]["replay_window_coverage_facts"]
            )
        elif case == "derived_only":
            assert gate["reason"] == "policy_raw_qualification_not_ready"
        elif case in {"overlap", "missing", "bad_dates"}:
            assert gate["reason"] == "policy_raw_qualification_not_ready"
        elif case == "retry_recovery":
            assert raw["status"] == "error"
            assert raw["reason"] == "isolated_replay_failed"
        else:
            assert raw["status"] == "ready"


def test_registry_write_gate_rejects_formal_training_overlap_even_when_raw_winner() -> None:
    temporal = _apply_temporal_oos_qualification(
        fairness_window_qualification={"required_for_replace_decision": True},
        challenger_training_as_of_date="2026-07-24",
        compare_window_start="2026-06-22", compare_window_end="2026-07-24",
    )
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
        "policy_raw_compare": {
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "overlap_diagnostic",
            "compare_summary": {"evaluation_target_source": "policy_raw_seat_local",
                                "policy_raw_execution_evidence": {"fairness_window_qualification": temporal}},
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "rolling_research_account_evidence": _continuous_account_evidence(),
            },
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "temporal_oos_qualification": {"status": "research_current_overlap"},
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
            "as_of_date": "2026-07-24",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_policy_raw_qualification_missing"


def test_registry_write_gate_rejects_known_fallback_policy_raw_source() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "model_gate_passed",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "policy_raw_compare": _attach_canonical_policy_raw_qualification({
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "post_training_oos",
                "evidence_source": "research_paired_fair25d_fallback",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "rolling_research_account_evidence": _continuous_account_evidence(),
            }),
            "formal_reference_eval": {
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-06-05",
                    "compare_window_start": "2026-06-08",
                    "compare_window_end": "2026-07-10",
                    "can_be_used_for_replace_decision": True,
                }
            },
        },
        runtime_metadata={"training_release_lane": "formal_challenger"},
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_fallback_policy_raw_evidence_not_allowed"


def test_registry_write_gate_rejects_legacy_45k_policy_raw_evidence() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "post_training_oos",
            "policy_raw_compare": _attach_canonical_policy_raw_qualification({
                "status": "ready",
                "winner": "challenger",
                "account_seed_content_digest": "legacy-45k-seed-digest",
            }),
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert (
        gate["reason"]
        == "formal_challenger_policy_raw_equal_seat_account_contract_invalid"
    )


def test_registry_write_gate_rejects_static_account_policy_raw_evidence() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "policy_raw_challenger_wins",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
        "policy_raw_compare": _attach_canonical_policy_raw_qualification({
            "status": "ready",
            "winner": "challenger",
            "promotion_metric_scope": "recent_fair25d",
            "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
            "promotion_metric_scope_facts": _recent_fair25d_facts(
                "2026-06-20", "2026-06-22", "2026-07-24"
            ),
            "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
            "compare_summary": _policy_raw_temporal_summary(
                "2026-06-20", "2026-06-22", "2026-07-24", promotion_metric_scope="recent_fair25d"
            ),
            }),
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert (
        gate["reason"]
        == "formal_challenger_policy_raw_continuous_account_evidence_invalid"
    )

def test_registry_write_gate_rejects_policy_raw_single_seed_winner() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "policy_raw_challenger_wins"},
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "recent_fair25d",
            "policy_raw_compare": _attach_canonical_policy_raw_qualification({
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "recent_fair25d",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "promotion_metric_scope_facts": _recent_fair25d_facts(
                    "2026-06-20", "2026-06-22", "2026-07-24"
                ),
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "rolling_research_account_evidence": _continuous_account_evidence(),
            }),
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_requires_completed_cross_seed_confirmation"


def test_registry_write_gate_ignores_formal_profitability_evidence_for_non_formal_lane() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "promote"},
        challenger_summary={
            "status": "ready",
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "insufficient"},
                },
            },
        },
        runtime_metadata={},
    )

    assert bool(gate.get("allowed")) is True
    assert str(gate.get("reason") or "") == "promotion_and_compare_summary_ready"


def test_registry_write_gate_ignores_stale_formal_semantics_but_still_requires_policy_raw() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={"promoted": True, "reason": "model_gate_passed"},
        challenger_summary={
            "status": "ready",
            "effective_25d_evidence_status": "ok",
            "formal_reference_eval": {
                "status": "executed",
                "evidence_source": "research_paired_fair25d_fallback",
                "temporal_oos_qualification": {"status": "ok"},
                "incumbent_compare_candidate": {
                    "artifact_id": "incumbent_artifact",
                    "summary": {"effective_25d_evidence_status": "ok"},
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
        },
    )

    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_policy_raw_qualification_missing"


def test_registry_write_gate_does_not_let_formal_or_legacy_baseline_veto_raw_consensus() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "promoted": True,
            "reason": "policy_raw_challenger_wins",
            "cross_seed_confirmation_required": True,
            "cross_seed_promotion_final": True,
            "cross_seed_prior_run_id": "seed1-run",
        },
        challenger_summary={
            "status": "ready",
            "promotion_metric_scope": "recent_fair25d",
            "policy_raw_compare": _attach_canonical_policy_raw_qualification({
                "status": "ready",
                "winner": "challenger",
                "promotion_metric_scope": "recent_fair25d",
                "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
                "promotion_metric_scope_facts": _recent_fair25d_facts(
                    "2026-06-19", "2026-06-22", "2026-07-24"
                ),
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "compare_summary": _policy_raw_temporal_summary(
                    "2026-06-19", "2026-06-22", "2026-07-24", promotion_metric_scope="recent_fair25d"
                ),
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "rolling_research_account_evidence": _continuous_account_evidence(),
            }),
            "formal_reference_eval": {
                "status": "executed",
                "execution_semantics": "legacy_formal_semantics",
                "temporal_oos_qualification": {
                    "status": "ok",
                    "challenger_training_as_of_date": "2026-07-24",
                    "compare_window_start": "2026-07-27",
                    "compare_window_end": "2026-08-28",
                    "can_be_used_for_replace_decision": True,
                },
            },
        },
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "formal_challenger",
            "as_of_date": "2026-06-19",
            "compare_baseline_run_id": "legacy-formal-baseline",
            "compare_baseline_as_of_date": "2026-07-31",
            "compare_baseline_source": "legacy_formal_compare",
            "prepared_training_data_identity": _prepared_training_identity(),
            "training_policy_config_snapshot": _training_policy_snapshot(),
            "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
            "relative_cross_seed_prior": {"identity": {"as_of_date": "2026-06-19", "selection_identity": {
                "prepared_training_data_identity": _prepared_training_identity(),
                "training_policy_config_snapshot": _training_policy_snapshot(),
                "training_risk_config_snapshot": _paired_execution_evidence()["shared_execution_condition_identity"]["evaluation_risk_config_snapshot"],
            }}, "policy_raw_compare": {
                "shared_execution_condition_identity": _paired_execution_evidence()["shared_execution_condition_identity"],
                "bound_market_env": _paired_bound_market_env_identity(),
        "sector_calibration": _paired_sector_calibration_identity(),
                "compare_window_start": "2026-06-22", "compare_window_end": "2026-07-24",
                "promotion_metric_scope": "recent_fair25d",
                "promotion_metric_scope_facts": _recent_fair25d_facts(
                    "2026-06-19", "2026-06-22", "2026-07-24"
                ),
                "compare_summary": _policy_raw_temporal_summary(
                    "2026-06-19", "2026-06-22", "2026-07-24", promotion_metric_scope="recent_fair25d"
                ),
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt("2026-07-24"),
            }},
        },
    )

    # A legacy baseline without the canonical prior-seed qualification fact is
    # insufficient evidence; it cannot veto or substitute for the paired
    # recent-F25D qualification.
    assert gate["allowed"] is False
    assert gate["reason"] == "formal_challenger_prior_policy_raw_qualification_not_ready"


def test_registry_write_gate_blocks_diagnostic_only_even_when_promoted() -> None:
    gate = _evaluate_registry_write_gate(
        promotion_decision={
            "decision": "promote",
            "promoted": True,
            "reason": "model_gate_passed",
        },
        challenger_summary={"status": "ready"},
        runtime_metadata={
            "training_release_lane": "formal_challenger",
            "request_purpose": "same_pool_paired_control",
            "as_of_date": "2026-06-26",
            "compare_baseline_as_of_date": "2026-06-26",
        },
    )

    assert bool(gate.get("allowed")) is False
    assert str(gate.get("reason") or "") == "diagnostic_only_forbids_registry_write"


def test_pretrain_sector_freeze_rejects_an_existing_different_binding(tmp_path: Path) -> None:
    target = tmp_path / "policy_raw_compare"
    target.mkdir()
    path = target / "policy_raw_compare_request.json"
    days = _fair25_days("2026-04-23")
    existing_binding = _paired_sector_calibration_identity()
    new_binding = _paired_sector_calibration_identity()
    challenger = _require_mapping(new_binding["challenger"])
    heat = _require_mapping(challenger["trend"])
    heat["heat_strength_high"] = 0.91
    challenger["trend"] = heat
    new_binding["challenger"] = challenger
    original = json.dumps({
        "evaluation_trading_days": days,
        "promotion_metric_scope_facts": {},
        "sector_calibration": existing_binding,
    }).encode()
    path.write_bytes(original)
    result = _build_policy_raw_compare_sidecar_contract(
        run_dir=tmp_path, run_id="existing", trader_type="trend", as_of_date=days[-1],
        artifact_id="candidate", challenger_compare_summary={}, challenger_compare_score=0.0,
        promotion_decision={}, compatibility_signature={}, fair25d_trading_days=days,
        promotion_metric_scope="recent_fair25d", promotion_metric_scope_facts={},
        frozen_sector_calibration=new_binding,
    )
    assert result["reason"] == "policy_raw_frozen_sector_calibration_identity_mismatch"
    assert path.read_bytes() == original
