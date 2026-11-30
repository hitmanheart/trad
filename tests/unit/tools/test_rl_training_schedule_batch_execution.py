"""
文件路径：tests/unit/tools/test_rl_training_schedule_batch_execution.py
文件名：test_rl_training_schedule_batch_execution.py
文件职责：验证正式 RL schedule CLI 的 batch 执行、子进程协调与状态写入边界。
"""

import hashlib
import json
from argparse import Namespace
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from share.contracts.model_version_contracts import (
    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
    RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
    RL_SERVING_DATE_SEMANTICS,
)
from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from tools.rl_training_schedule_audit_helpers import _latest_snapshot_trade_date_ymd_from_receipts
from tools.run_rl_training_from_schedule import (
    _build_active_task_payload_from_parallel_event,
    _build_parallel_child_command,
    _build_trader_plan_context,
    _prepare_trader_plan_contexts,
)


def _training_policy_snapshot():
    config = {"schema_version": 1, "stop_loss_policy": {"enabled": True}}
    encoded = json.dumps(config, ensure_ascii=True, sort_keys=True, separators=(",", ":")).encode()
    return {"schema_version": 1, "config": config, "config_sha256": hashlib.sha256(encoded).hexdigest()}


def test_formal_repeat_resume_calendar_uses_canonical_resolver(monkeypatch):
    from tools import rl_training_schedule_batch_helpers as helpers
    from zservices.training import rl_training_runtime_eval_flow_helpers as evaluation

    days = ["2026-06-11", "2026-06-12"]
    calls = []

    def resolve_days(*, as_of_date, horizon_days):
        calls.append((as_of_date, horizon_days))
        return days

    monkeypatch.setattr(evaluation, "_resolve_formal_reference_trading_days", resolve_days)
    assert helpers._resolve_formal_reference_trading_days(as_of_date="2026-06-12", horizon_days=2) == days
    assert calls == [("2026-06-12", 2)]


def _snapshot_input_receipt(*, start="2026-06-10", end="2026-07-16", generation="fixture-generation"):
    marker = {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
              "generation_id": generation, "required_end_ymd": end.replace("-", "")}
    marker_bytes = json.dumps(marker, sort_keys=True).encode()
    body = {
        "schema_version": "trad_data_snapshot_input_receipt_v1",
        "coverage_start_date": start, "coverage_end_date": end,
        "files": [{"family": "snapshot_generation", "trade_date": "",
                   "relative_path": ".trad_snapshot_generation.json", "required_columns": [],
                   "expected_json_values": {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"},
                   "status": "ready", "size_bytes": len(marker_bytes),
                   "sha256": hashlib.sha256(marker_bytes).hexdigest(),
                   "observed_json_schema": {"schema_version": "trad_data_snapshot_generation_v1", "status": "ready"}}],
    }
    return {**body, "status": "ready", "file_count": 1, "issues": [], "facts_only": True,
            "content_digest": hashlib.sha256(json.dumps(body, ensure_ascii=False, sort_keys=True,
                                                        separators=(",", ":")).encode()).hexdigest()}


def _shared_execution_identity():
    from zservices.trading.named_seat_order_execution import NAMED_SEAT_EXECUTION_SEMANTICS

    def digest(value):
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()

    days = [(date(2026, 8, 16) + timedelta(days=index)).isoformat() for index in range(26)]
    from dataclasses import asdict

    from config.unified_schema import RiskManagementConfig
    risk_config = asdict(RiskManagementConfig())
    body = {
        "identity_version": "production_aligned_shared_execution_conditions_v1",
        "evaluation_risk_config_snapshot": {"schema_version": 1, "config": risk_config, "config_sha256": digest(risk_config)},
        "evaluation_policy_config_snapshot": _training_policy_snapshot(),
        "execution_semantics": NAMED_SEAT_EXECUTION_SEMANTICS, "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
        "commission": 0.0003, "slippage": 0.001, "cost_model_id": "fixture_cost_v1",
        "calendar_digest": digest(days), "expected_transition_count": 25,
        "transition_market_identities": [{
            "plan_date": days[index], "execution_date": days[index + 1], "universe_count": 1,
            "universe_digest": digest(["000001.SZ"]),
            "daily_digest": digest({"000001.SZ": {"open": 10.0 + index / 10}}),
            "limit_digest": digest({"000001.SZ": {"up_limit": 11.0}}),
            "suspend_digest": digest([]), "calendar_digest": digest(days[index:index + 2]),
        } for index in range(25)],
    }
    return {**body, "status": "ok", "reasons": [], "facts_only": True, "content_digest": digest(body)}


def _bound_market_env_identity(trader: str = "trend"):
    return {"challenger": {trader: {"status": "disabled"}}, "incumbent": {trader: {"status": "disabled"}}}


def _sector_calibration_identity(trader: str = "trend"):
    return {
        lane: {trader: {"binding_version": "legacy_runtime_snapshot",
                       "heat_strength_high": 0.3 if lane == "challenger" else 0.2,
                       "heat_strength_low": -0.2}}
        for lane in ("challenger", "incumbent")
    }


def _bind_temporal_compare_fixture(compare, *, cutoff="2026-06-10") -> None:
    from zservices.training.rl_training_runtime_schedule import (
        _apply_temporal_oos_qualification,
        build_policy_raw_qualification_facts,
    )

    compare["promotion_metric_scope"] = "recent_fair25d"
    recent_facts = {
        "freshness_status": "ok",
        "preflight_status": "success",
        "latest_mature_trading_day": str(compare["compare_window_end"]),
        "evaluation_end": str(compare["compare_window_end"]),
        "evaluation_window_start": str(compare["compare_window_start"]),
        "training_as_of_date": cutoff,
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "trading_day_lag": 0,
        "max_trading_day_lag": 3,
        "calendar_trading_days": [str(compare["compare_window_end"])],
        "selection_policy": "pre_registered_single_candidate",
    }
    compare["promotion_metric_scope_facts"] = recent_facts
    fairness = _apply_temporal_oos_qualification(
        fairness_window_qualification={
            "facts_source": "replay_window_coverage_facts",
            "required_for_replace_decision": True,
            "can_be_used_for_replace_decision": True,
            "expected_trading_days": 25,
            "complete_trading_days": 25,
            "missing_days_union_count": 0,
        },
        challenger_training_as_of_date=cutoff,
        compare_window_start=compare["compare_window_start"], compare_window_end=compare["compare_window_end"],
    )
    compare["policy_raw_fairness_qualification"] = build_policy_raw_qualification_facts(
        challenger_fairness=fairness,
        incumbent_fairness={"can_be_used_for_replace_decision": True},
        promotion_metric_scope="recent_fair25d",
        recent_fair25d_status="ok",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )
    compare["compare_summary"] = {
        "window_start": str(compare.get("compare_window_start") or ""),
        "window_end": str(compare.get("compare_window_end") or ""),
        "promotion_metric_scope_facts": recent_facts,
        "policy_raw_execution_evidence": {
            "fairness_window_qualification": fairness,
            "actual_execution_alignment": {
                "status": "ok",
                "checked_execution_day_count": 25,
                "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
            },
        },
    }


def _bind_temporal_result_fixture(result, tmp_path: Path, *, cutoff="2026-06-10") -> None:
    _bind_temporal_compare_fixture(result["promotion_decision"]["policy_raw_compare"], cutoff=cutoff)
    tmp_path.mkdir(parents=True, exist_ok=True)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"as_of_date": cutoff, "metadata": {"as_of_date": cutoff}}), encoding="utf-8")
    result["manifest_path"] = str(manifest)


@pytest.mark.parametrize(
    ("entry", "case"),
    [
        ("batch", "before"),
        ("batch", "execution_v1"),
        ("batch", "execution_mixed"),
        ("batch", "execution_missing"),
        ("batch", "equal"),
        ("batch", "created_on_first_plan_day"),
        ("batch", "created_on_first_plan_day_bjt"),
        ("batch", "after"),
        ("batch", "missing_version"),
        ("batch", "missing_file"),
        ("batch", "invalid_date"),
        ("scheduler", "before"),
        ("scheduler", "execution_v1"),
        ("scheduler", "execution_mixed"),
        ("scheduler", "execution_missing"),
        ("scheduler", "equal"),
        ("scheduler", "after"),
        ("scheduler", "created_on_first_plan_day"),
        ("scheduler", "created_on_first_plan_day_bjt"),
    ],
)
def test_seed2_dispatch_requires_valid_market_env_registry_cutoff(
    entry: str, case: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copy import deepcopy

    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare
    from tools import rl_training_schedule_batch_helpers as helpers
    from zservices.market_env.daily_facts_runtime import resolve_market_env_model_context
    from zservices.market_env.model_management import ModelRegistry, ModelVersion
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_bound_market_env_digest

    compare = _policy_raw_compare()
    result = {"success": True, "promotion_decision": {"policy_raw_compare": compare}}
    _bind_temporal_result_fixture(result, tmp_path / "run")
    if case.startswith("execution_"):
        alignment = compare["compare_summary"]["policy_raw_execution_evidence"]["actual_execution_alignment"]
        if case == "execution_missing":
            alignment.pop("execution_identity_scopes")
        else:
            alignment["execution_identity_scopes"] = ["named_seat_execution_input_sha256_v1"]
            if case == "execution_mixed":
                alignment["execution_identity_scopes"].append("named_seat_execution_input_sha256_v2")
    monkeypatch.chdir(tmp_path)
    registry = ModelRegistry("models/registry")
    version_id = "batch-pit-model"
    market_env_case = "before" if case.startswith("execution_") else case
    fit_end = {
        "before": "2026-06-09",
        "created_on_first_plan_day": "2026-06-09",
        "created_on_first_plan_day_bjt": "2026-06-09",
        "equal": "2026-06-11",
        "invalid_date": "invalid",
    }.get(market_env_case, "2026-06-12")
    # The contradictory metadata in "equal" isolates the fit cutoff from the creation-date check.
    created_at = datetime(2026, 6, 9, 20) if market_env_case in ("before", "equal") else datetime(2026, 6, 12)
    if market_env_case == "created_on_first_plan_day":
        created_at = datetime(2026, 6, 10, 10)
    if market_env_case == "created_on_first_plan_day_bjt":
        created_at = datetime(2026, 6, 9, 16, 1, tzinfo=UTC)
    registry.register_version(ModelVersion(
        version_id=version_id, model_type="KMeansTransformer", config_hash="fixture",
        created_at=created_at, training_data_hash="fixture",
        performance_metrics={"sample_dates": {"start": "2025-01-01", "end": fit_end}},
        model_size_mb=0.0, tags=["market_env"],
    ))
    model_path = tmp_path / "models" / "registry" / "models" / f"{version_id}.pkl"
    model_path.parent.mkdir()
    # The metadata consumer hashes these bytes; it does not load or infer a model.
    model_path.write_bytes(b"isolated registry metadata fixture")
    bound_version = "unregistered-model" if case == "missing_version" else version_id
    node = {
        "model_version_id": bound_version, "index_symbol": "000001.SH",
        "range_start": "2026-06-10", "range_end": "2026-07-16",
        "frame": {
            "stage": "replay_bound_market_env",
            "contract_version": "pandas_hash_pandas_object_le_u64_active_basket_warmup_v2",
            "sha256": "a" * 64, "pandas_version": "fixture", "symbol_count": 1,
            "row_count": 26, "column_count_min": 1, "column_count_max": 1,
            "covers": ["symbol", "index", "columns", "dtype", "values"],
        },
    }
    compare["bound_market_env"] = {lane: {"trend": deepcopy(node)} for lane in ("challenger", "incumbent")}
    if case == "missing_file":
        model_path.rename(model_path.with_suffix(".unavailable"))
    context = resolve_market_env_model_context(bound_version)
    assert context["status"] == {
        "missing_version": "model_version_missing", "missing_file": "model_file_missing",
    }.get(case, "ready")
    if context["status"] == "ready":
        assert context["model_training_sample_end_date"] == fit_end
    assert resolve_policy_raw_bound_market_env_digest(compare)
    registry_before = registry.versions_file.read_bytes()
    manifest = Path(result["manifest_path"])
    manifest_before = manifest.read_bytes()
    dispatched_repeats: list[int] = []
    expect_seed2 = case == "before"

    def dispatch_training(**kwargs):
        repeat_index = kwargs["extra_metadata"]["repeat_index"]
        dispatched_repeats.append(repeat_index)
        return result if repeat_index == 1 else {"success": True, "run_id": "seed2"}

    if entry == "scheduler":
        from zservices.jobs.data_update_scheduler.scheduler_training_mixin import DataUpdateSchedulerTrainingMixin
        from zservices.jobs.data_update_scheduler.state_store import DataUpdateTask
        from zservices.jobs.data_update_scheduler.task_defs import DataUpdateTaskType
        from zservices.training import rl_training_runtime

        incumbent_registry = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
        incumbent_registry.parent.mkdir()
        incumbent_registry.write_text(json.dumps({"incumbents": {"trend": {
            "artifact_id": compare["incumbent_artifact_id"],
        }}}), encoding="utf-8")
        incumbent_before = incumbent_registry.read_bytes()
        result.update({"trader_type": "trend", "run_id": "seed1", "artifact_id": "challenger"})
        result["promotion_decision"]["incumbent_artifact_id"] = compare["incumbent_artifact_id"]
        primary_manifest = json.loads(manifest_before)
        primary_manifest["metadata"].update({
            "repeat_group_id": "test-market-env-cutoff:trend:formal",
            "candidate_snapshot_path": "runtime_data/candidate_history/2026-06-10_candidates.json",
            "candidate_snapshot_as_of_date": "2026-06-10",
        })
        manifest.write_text(json.dumps(primary_manifest), encoding="utf-8")
        manifest_before = manifest.read_bytes()

        monkeypatch.setattr(rl_training_runtime, "run_scheduled_trader_rl_training_job", dispatch_training)
        task = DataUpdateTask(
            task_id="test-market-env-cutoff", task_type=DataUpdateTaskType.RL_TRAINING,
            metadata={
                "trader_type": "trend", "schedule_mode": "formal", "as_of_date": "2026-06-10",
                "formal_repeat_runs": 2, "formal_repeat_selection_mode": "same_pool",
            },
        )
        assert DataUpdateSchedulerTrainingMixin()._execute_rl_training_task(task, "market-env-cutoff")
        assert dispatched_repeats == ([1, 2] if expect_seed2 else [1])
        if not expect_seed2:
            repeats = task.metadata["rl_training_repeats"]
            assert isinstance(repeats, list) and len(repeats) == 2
            skipped = repeats[1]
            assert isinstance(skipped, dict)
            assert skipped["status"] == "skipped"
            assert skipped["skip_reason"] == "primary_paired_policy_raw_compare_not_passed"
        assert incumbent_registry.read_bytes() == incumbent_before
        assert registry.versions_file.read_bytes() == registry_before
        assert manifest.read_bytes() == manifest_before
        return

    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", dispatch_training)
    repeat_plan = [
        {
            "repeat_index": index,
            "repeat_total": 2,
            "seed": 41 + index,
            "repeat_selection_mode": mode,
            "extra_metadata": {
                "repeat_index": index,
                "schedule_mode": "formal",
                "formal_repeat_confirmation_required": True,
                "selection_reuse_run_id": "frozen-pool",
            },
        }
        for index, mode in ((1, "new_pool"), (2, "same_pool"))
    ]
    batch = {"results_by_trader_type": {}}
    helpers._run_serial_trader_training_batches(
        traders=["trend"],
        trader_plan_contexts={"trend": {"repeat_plan": repeat_plan}},
        args=Namespace(dry_run=False),
        results=batch,
        write_results=lambda: None,
    )

    assert dispatched_repeats == ([1, 2] if expect_seed2 else [1])
    if not expect_seed2:
        repeat = batch["results_by_trader_type"]["trend"]["repeat_results"][1]
        assert repeat["status"] == "skipped"
        assert repeat["skip_reason"] == "primary_paired_policy_raw_compare_not_passed"
    assert registry.versions_file.read_bytes() == registry_before
    assert manifest.read_bytes() == manifest_before


@pytest.mark.parametrize("case", [
    "valid", "canonical_only", "missing_manifest", "invalid_manifest", "manifest_date_conflict",
    "missing_cutoff", "training_after_window", "wrong_start", "wrong_end", "legacy_conflict_ignored", "string_permission",
])
def test_seed1_preliminary_binds_actual_oos_dates(case: str, tmp_path: Path) -> None:
    from copy import deepcopy

    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare
    from zservices.training.rl_training_runtime_schedule import primary_policy_raw_repeat_preliminary_passed

    result = {"success": True, "promotion_decision": {"policy_raw_compare": _policy_raw_compare()}}
    _bind_temporal_result_fixture(result, tmp_path)
    valid = deepcopy(result)
    manifest = Path(result["manifest_path"])
    original = manifest.read_bytes()
    compare = result["promotion_decision"]["policy_raw_compare"]
    qualification = compare["compare_summary"]["policy_raw_execution_evidence"]["fairness_window_qualification"]["temporal_oos_qualification"]
    expected = case in {"valid", "canonical_only", "legacy_conflict_ignored"}
    if case == "canonical_only":
        compare["policy_raw_execution_evidence"] = {
            "actual_execution_alignment": compare["compare_summary"]["policy_raw_execution_evidence"]["actual_execution_alignment"],
        }
        compare.pop("compare_summary")
    elif case == "missing_manifest":
        result["manifest_path"] = str(tmp_path / "missing.json")
    elif case == "invalid_manifest":
        manifest.write_text("{", encoding="utf-8")
    elif case == "manifest_date_conflict":
        manifest.write_text(json.dumps({"as_of_date": "2026-06-09", "metadata": {"as_of_date": "2026-06-10"}}), encoding="utf-8")
    elif case == "missing_cutoff":
        manifest.write_text(json.dumps({"metadata": {}}), encoding="utf-8")
    elif case == "training_after_window":
        manifest.write_text(json.dumps({"as_of_date": "2026-07-17", "metadata": {"as_of_date": "2026-07-17"}}), encoding="utf-8")
    elif case == "wrong_start":
        compare["policy_raw_fairness_qualification"]["temporal_oos_qualification"][
            "compare_window_start"
        ] = "2026-06-12"
    elif case == "wrong_end":
        compare["policy_raw_fairness_qualification"]["temporal_oos_qualification"][
            "compare_window_end"
        ] = "2026-07-15"
    elif case == "legacy_conflict_ignored":
        compare["compare_summary"]["temporal_oos_qualification"] = {**qualification, "status": "unavailable"}
    elif case == "string_permission":
        qualification["can_be_used_for_replace_decision"] = "true"
        compare["policy_raw_fairness_qualification"]["challenger_fairness_window_qualification"][
            "can_be_used_for_replace_decision"
        ] = "true"
    before = manifest.read_bytes()
    for _attempt in range(2):
        assert primary_policy_raw_repeat_preliminary_passed(result=result) is expected
    assert manifest.read_bytes() == before
    manifest.write_bytes(original)
    assert primary_policy_raw_repeat_preliminary_passed(result=valid) is True


@pytest.mark.parametrize("bad_facts", [None, "missing_calendar", "lag_mismatch", "end_mismatch", "identity_end_mismatch"])
def test_seed1_preliminary_accepts_only_valid_recent_fair25d_for_formal_repeat(
    bad_facts: str | None, tmp_path: Path
) -> None:
    from copy import deepcopy

    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare
    from zservices.training.rl_training_runtime_schedule import primary_policy_raw_repeat_preliminary_passed

    result = {"success": True, "promotion_decision": {"policy_raw_compare": _policy_raw_compare()}}
    _bind_temporal_result_fixture(result, tmp_path)
    compare = result["promotion_decision"]["policy_raw_compare"]
    compare["promotion_metric_scope"] = "recent_fair25d"
    summary = compare["compare_summary"]
    summary["compare_window_start"] = compare["compare_window_start"]
    summary["compare_window_end"] = compare["compare_window_end"]
    summary["promotion_metric_scope_facts"] = {
        "freshness_status": "ok",
        "preflight_status": "success",
        "latest_mature_trading_day": "2026-07-16",
        "evaluation_end": "2026-07-16",
        "evaluation_window_start": compare["compare_window_start"],
        "training_as_of_date": "2026-06-10",
        "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
        "trading_day_lag": 0,
        "calendar_trading_days": ["2026-07-16"],
        "selection_policy": "pre_registered_single_candidate",
    }
    compare["promotion_metric_scope_facts"] = dict(summary["promotion_metric_scope_facts"])
    valid = deepcopy(result)
    from zservices.training.rl_training_runtime_schedule import _resolve_recent_fair25d_freshness_status

    assert _resolve_recent_fair25d_freshness_status(
        {**summary, "promotion_metric_scope_facts": summary["promotion_metric_scope_facts"]}
    )[0] == "ok"
    assert primary_policy_raw_repeat_preliminary_passed(result=valid) is True
    # Production reports keep the window in report identity and may append
    # derived freshness aliases without changing the frozen facts.
    summary.pop("compare_window_start", None)
    summary.pop("compare_window_end", None)
    summary["promotion_metric_scope_facts"]["evaluation_start"] = compare["compare_window_start"]
    summary["promotion_metric_scope_facts"]["training_cutoff"] = "2026-06-10"
    compare["promotion_metric_scope_facts"] = dict(summary["promotion_metric_scope_facts"])
    assert primary_policy_raw_repeat_preliminary_passed(result=result) is True
    if bad_facts is None:
        return
    facts = summary["promotion_metric_scope_facts"]
    if bad_facts == "missing_calendar":
        facts.pop("calendar_trading_days")
    elif bad_facts == "lag_mismatch":
        facts["trading_day_lag"] = 1
    elif bad_facts == "end_mismatch":
        facts["evaluation_end"] = "2026-07-15"
    elif bad_facts == "identity_end_mismatch":
        compare["compare_window_end"] = "2026-07-15"
    assert primary_policy_raw_repeat_preliminary_passed(result=result) is False


@pytest.mark.parametrize("change", ["same", "missing", "bad_hash", "wrong_window", "same_day_start", "not_ready"])
def test_seed1_preliminary_requires_valid_evaluation_snapshot(change, tmp_path: Path):
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare
    from tools import rl_training_schedule_batch_helpers as helpers
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_snapshot_input_digest

    compare = _policy_raw_compare()
    compare["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt()
    result = {"success": True, "promotion_decision": {"policy_raw_compare": compare}}
    _bind_temporal_result_fixture(result, tmp_path)
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is True
    if change == "missing":
        compare.pop("evaluation_snapshot_input_receipt")
    elif change == "bad_hash":
        compare["evaluation_snapshot_input_receipt"]["files"][0]["sha256"] = "0" * 64
    elif change == "wrong_window":
        compare["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(end="2026-07-15")
    elif change == "same_day_start":
        compare["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(start="2026-06-11")
    elif change == "not_ready":
        compare["evaluation_snapshot_input_receipt"]["status"] = "not_ready"
    digest = resolve_policy_raw_snapshot_input_digest(compare)
    assert bool(digest) is (change == "same")
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is (change == "same")


@pytest.mark.parametrize("change", ["same", "schema", "status", "family", "path", "duplicate", "issues", "wrong_end", "bool_count"])
def test_evaluation_snapshot_digest_consumes_real_producer_receipt(tmp_path: Path, change: str):
    from zservices.data.trad_data_snapshot_runtime import (
        SNAPSHOT_GENERATION_MARKER_NAME,
        SnapshotInputFileRequirement,
        build_snapshot_input_receipt,
    )
    from zservices.training.rl_training_runtime_schedule import resolve_policy_raw_snapshot_input_digest

    (tmp_path / SNAPSHOT_GENERATION_MARKER_NAME).write_text(json.dumps({
        "schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
        "generation_id": "actual-producer-fixture", "required_end_ymd": "20260716",
    }), encoding="utf-8")
    receipt = build_snapshot_input_receipt(
        unified_root=tmp_path, coverage_start_date="2026-06-10", coverage_end_date="2026-07-16",
        requirements=[SnapshotInputFileRequirement(
            family="snapshot_generation", relative_path=SNAPSHOT_GENERATION_MARKER_NAME,
            expected_json_values=(("schema_version", "trad_data_snapshot_generation_v1"), ("status", "ready")),
        )],
    )
    compare = {"compare_window_start": "2026-06-11", "compare_window_end": "2026-07-16",
               "evaluation_snapshot_input_receipt": receipt}
    if change == "schema":
        receipt["schema_version"] = "legacy"
    elif change == "status":
        receipt["files"][0]["status"] = "missing"
    elif change == "family":
        receipt["files"][0]["family"] = "other-data"
    elif change == "path":
        receipt["files"][0]["relative_path"] = "../.trad_snapshot_generation.json"
    elif change == "duplicate":
        receipt["files"] *= 2
        receipt["file_count"] = 2
    elif change == "issues":
        receipt["issues"] = [{"reason": "missing_input"}]
    elif change == "wrong_end":
        receipt["coverage_end_date"] = "2026-07-15"
    elif change == "bool_count":
        receipt["file_count"] = True
    if change != "same":
        stable = {key: receipt[key] for key in ("schema_version", "coverage_start_date", "coverage_end_date", "files")}
        receipt["content_digest"] = hashlib.sha256(json.dumps(stable, ensure_ascii=False, sort_keys=True,
                                                             separators=(",", ":")).encode()).hexdigest()
    digest = resolve_policy_raw_snapshot_input_digest(compare)
    assert bool(digest) is (change == "same")
    if change == "same":
        assert digest == receipt["content_digest"]


def _as_str_object_dict(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in value.items()}


def _patch_scheduled_training_job(monkeypatch, mod: object, fake_job: object) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(mod, "run_scheduled_trader_rl_training_job", fake_job)
    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", fake_job)


def _write_test_incumbent_registry(tmp_path: Path, traders: list[str]) -> None:
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    trader: {
                        "artifact_id": f"{trader}-incumbent-artifact",
                        "manifest_path": (
                            f"/app/runtime_data/training_runs/{trader}_incumbent_run/manifest.json"
                        ),
                    }
                    for trader in traders
                }
            }
        ),
        encoding="utf-8",
    )


def _build_args(**overrides: object) -> Namespace:
    payload = {
        "device": "cpu",
        "seed": 42,
        "reuse_selection_from_run_id": "",
        "compare_baseline_run_id": "",
        "force_disable_fundamental": False,
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_schema_version": "",
        "research_action_space_family": "",
        "buy_execution_projection_mode": "",
        "allow_retired_research_projection_replay": False,
        "research_continuous_action_mean_init": None,
        "research_continuous_action_log_std_init": None,
        "research_algorithm_seed": None,
        "allow_diagnostic_schedule": False,
        "smoke_eval_episodes": 1,
        "smoke_stage1_timesteps": 512,
        "smoke_stage2_timesteps": 256,
        "smoke_invalid_action_penalty": None,
        "trader_types": "stable,trend",
        "max_parallel_traders": 2,
        "max_broad_symbols": None,
        "max_fine_symbols": None,
        "formal_candidate_snapshot_path": "",
        "formal_candidate_selector_version_id": "",
        "dry_run": False,
    }
    payload.update(overrides)
    return Namespace(**payload)


@pytest.fixture(autouse=True)
def _provide_authoritative_training_date_for_batch_tests(monkeypatch) -> Callable[..., str | None]:
    """Keep CLI tests explicit about having a completed snapshot date."""
    from tools import rl_training_schedule_batch_helpers as helpers

    actual_resolver = helpers._latest_snapshot_trade_date_ymd_from_receipts
    monkeypatch.setattr(
        helpers,
        "_latest_snapshot_trade_date_ymd_from_receipts",
        lambda **kwargs: "20260731",
    )
    return actual_resolver


def test_prepare_formal_batch_freezes_one_incumbent_registry_for_all_repeats(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": "stable-artifact",
                        "manifest_path": "/app/runtime_data/training_runs/stable_run/manifest.json",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    results: dict[str, object] = {"results_by_trader_type": {}}

    contexts = _prepare_trader_plan_contexts(
        sched={"stable": {"formal_repeat_runs": 2, "formal_repeat_selection_mode": "same_pool"}},
        args=_build_args(trader_types="stable"),
        mode="formal",
        bid="batch_freeze",
        as_of_date="2026-07-31",
        traders=["stable"],
        reuse_selection_map={},
        compare_baseline_map={"stable": "stable_run"},
        results=results,
    )

    frozen = _as_str_object_dict(results.get("frozen_incumbent_registry"))
    frozen_path = Path(str(frozen["path"]))
    assert frozen_path.exists()
    repeat_plan = contexts["stable"]["repeat_plan"]
    assert len(repeat_plan) == 2
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["frozen_incumbent_registry_path"] == frozen_path.as_posix()
        assert repeat_meta["frozen_incumbent_registry_batch_id"] == "batch_freeze"


def test_prepare_formal_batch_rejects_explicit_baseline_not_in_frozen_registry(
    monkeypatch, tmp_path: Path
) -> None:
    import pytest

    monkeypatch.chdir(tmp_path)
    registry_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    registry_path.parent.mkdir(parents=True)
    registry_path.write_text(
        json.dumps(
            {
                "incumbents": {
                    "stable": {
                        "artifact_id": "stable-artifact",
                        "manifest_path": "/app/runtime_data/training_runs/current_run/manifest.json",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="formal_batch_compare_baseline_mismatch"):
        _prepare_trader_plan_contexts(
            sched={"stable": {"formal_repeat_runs": 2}},
            args=_build_args(trader_types="stable"),
            mode="formal",
            bid="batch_mismatch",
            as_of_date="2026-07-31",
            traders=["stable"],
            reuse_selection_map={},
            compare_baseline_map={"stable": "different_run"},
            results={"results_by_trader_type": {}},
        )


def test_build_parallel_child_command_forces_single_trader_inner_run() -> None:
    args = _build_args(compare_baseline_run_id="stable=run_a")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert Path(out[1]) == Path(__file__).resolve().parents[3] / "tools" / "run_rl_training_from_schedule.py"
    assert "--inner-child-run" in out
    assert "--max-parallel-traders" in out
    idx = out.index("--max-parallel-traders")
    assert out[idx + 1] == "1"
    assert "--compare-baseline-run-id" in out
    assert not any(option.startswith("--smoke-") for option in out)


def test_build_parallel_smoke_child_command_forwards_smoke_overrides() -> None:
    args = _build_args(
        smoke_eval_episodes=3,
        smoke_stage1_timesteps=640,
        smoke_stage2_timesteps=320,
        smoke_invalid_action_penalty=0.005,
    )

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="smoke",
    )

    assert out[out.index("--smoke-eval-episodes") + 1] == "3"
    assert out[out.index("--smoke-stage1-timesteps") + 1] == "640"
    assert out[out.index("--smoke-stage2-timesteps") + 1] == "320"
    assert out[out.index("--smoke-invalid-action-penalty") + 1] == "0.005"


def test_formal_context_binds_canonical_candidate_history_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(),
        mode="formal",
        batch_id="batch",
        as_of_date="2026-07-14",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == "runtime_data/candidate_history/2026-07-14_candidate_symbols_by_trader.json"
    binding = _as_str_object_dict(meta.get("formal_candidate_snapshot_binding"))
    assert binding["expected_as_of_date"] == "2026-07-14"
    assert repeat_plan
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["candidate_snapshot_path"] == meta["candidate_snapshot_path"]
        assert repeat_meta["candidate_snapshot_as_of_date"] == "2026-07-14"
        assert repeat_meta["as_of_date"] == "2026-07-14"


def test_formal_context_binds_explicit_current_selector_candidate_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    selector_version = "lgbm_ranker__current"
    candidate_path = "runtime_data/research/current_selector_candidate.json"
    candidate_snapshot_path = tmp_path / candidate_path
    candidate_snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_snapshot_path.write_text(
        json.dumps(
            {
                "as_of_date": "2026-07-14",
                "stock_selector_version_id": selector_version,
                "stock_selection_by_trader": {"stable": {"selected_symbols": ["000001.SZ"]}},
            }
        ),
        encoding="utf-8",
    )
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(
            formal_candidate_snapshot_path=candidate_path,
            formal_candidate_selector_version_id=selector_version,
        ),
        mode="formal",
        batch_id="batch",
        as_of_date="2026-07-14",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == candidate_path
    assert meta["expected_candidate_stock_selector_version_id"] == selector_version
    assert meta["selection_reuse_summary_line"] == "选股池=冻结 current selector selected_symbols"
    binding = _as_str_object_dict(meta.get("formal_candidate_snapshot_binding"))
    assert binding["source"] == "explicit_readonly_current_selector_snapshot"
    assert binding["expected_stock_selector_version_id"] == selector_version
    for repeat in repeat_plan:
        repeat_meta = _as_str_object_dict(repeat.get("extra_metadata"))
        assert repeat_meta["candidate_snapshot_path"] == candidate_path


def test_smoke_context_binds_explicit_current_selector_candidate_snapshot(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)

    candidate_path = "runtime_data/research/2026-07-24_stock_selection_by_trader.json"
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="trend",
        cfg={},
        args=_build_args(
            formal_candidate_snapshot_path=candidate_path,
            formal_candidate_selector_version_id="lgbm_ranker__current",
        ),
        mode="smoke",
        batch_id="batch",
        as_of_date="2026-07-24",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == candidate_path
    assert meta["expected_candidate_stock_selector_version_id"] == "lgbm_ranker__current"
    assert meta["registry_write_enabled"] is False
    assert meta["registry_write_disabled_reason"] == "smoke_mode_no_registry_write"
    assert repeat_plan


def test_smoke_context_auto_binds_same_date_canonical_candidate_history(
    monkeypatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    candidate_path = (
        tmp_path
        / "runtime_data"
        / "candidate_history"
        / "2026-07-24_candidate_symbols_by_trader.json"
    )
    candidate_path.parent.mkdir(parents=True, exist_ok=True)
    candidate_path.write_text(
        json.dumps(
            {
                "request": {"as_of_date": "2026-07-24"},
                "candidate_symbols_by_trader": {
                    "stable": ["000001.SZ", "000002.SZ"]
                },
            }
        ),
        encoding="utf-8",
    )

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={},
        args=_build_args(),
        mode="smoke",
        batch_id="batch_auto_candidate_history",
        as_of_date="2026-07-24",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["candidate_snapshot_path"] == (
        "runtime_data/candidate_history/2026-07-24_candidate_symbols_by_trader.json"
    )
    assert meta["candidate_snapshot_as_of_date"] == "2026-07-24"
    binding = _as_str_object_dict(meta["research_candidate_snapshot_binding"])
    assert binding["status"] == "ready"
    assert binding["expected_as_of_date"] == "2026-07-24"
    assert repeat_plan


def test_formal_context_rejects_unpaired_explicit_candidate_binding(monkeypatch, tmp_path: Path) -> None:
    import pytest

    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="formal_candidate_snapshot_path"):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={},
            args=_build_args(formal_candidate_snapshot_path="runtime_data/research/current.json"),
            mode="formal",
            batch_id="batch",
            as_of_date="2026-07-14",
            reuse_selection_map={},
            compare_baseline_map={},
        )


def test_relative_cross_seed_prior_recovers_legacy_candidate_snapshot_date_from_selection(tmp_path: Path) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "as_of_date": "2026-07-16",
                    "seed": 101,
                    "repeat_group_id": "batch:explorer:formal",
                    "repeat_index": 1,
                    "training_policy_config_snapshot": {**_training_policy_snapshot(), "source": "seed1/policy.json"},
                    "training_risk_config_snapshot": {**_shared_execution_identity()["evaluation_risk_config_snapshot"], "source": "initial", "paper_active_override": {"path": "seed1/risk.json"}},
                },
                "selection": {
                    "candidate_snapshot_path": "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json",
                    "candidate_snapshot_as_of_date": "2026-07-16",
                },
            }
        ),
        encoding="utf-8",
    )

    prior = helpers._build_relative_cross_seed_prior(
        result={
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "trader_type": "explorer",
            "manifest_path": str(manifest_path),
            "promotion_decision": {
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
                    "shared_execution_condition_identity": _shared_execution_identity(),
                    "bound_market_env": _bound_market_env_identity("explorer"),
                    "sector_calibration": _sector_calibration_identity("explorer"),
                    "evaluation_snapshot_input_receipt": _snapshot_input_receipt(),
                    "promotion_metric_scope": "post_training_oos",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }
    )

    identity = _as_str_object_dict(prior.get("identity"))
    assert identity["candidate_snapshot_path"] == "runtime_data/candidate_history/2026-07-16_candidate_symbols_by_trader.json"
    assert identity["candidate_snapshot_as_of_date"] == "2026-07-16"
    assert prior["policy_raw_compare"]["evaluation_snapshot_input_receipt"] == _snapshot_input_receipt()
    restored = json.loads(json.dumps(prior))
    assert restored["identity"]["selection_identity"]["training_risk_config_snapshot"] == _shared_execution_identity()["evaluation_risk_config_snapshot"]
    assert restored["identity"]["selection_identity"]["training_policy_config_snapshot"] == _training_policy_snapshot()


@pytest.mark.parametrize("tamper", ["", "cutoff", "end", "overlap", "digest",
    "artifact_missing", "artifact_malformed", "artifact_stages_malformed", "artifact_nonstr", "artifact_blank",
    "artifact_mismatch", "artifact_request_mismatch", "artifact_result_mismatch",
    "cli:observation_schema_version", "cli:observation_profile", "cli:force_disable_fundamental",
    "cli:buy_execution_projection_mode", "cli:new_standard_precheck", "cli:formal_candidate_snapshot_path",
    "cli:formal_candidate_selector_version_id", "cli:formal_reference_selector_snapshot_root",
    "cli:frozen_optuna_summary_path", "cli:max_broad_symbols", "cli:research_algorithm_seed",
    "lane", "schedule:research_only", "schedule:diagnostic_only", "date_semantics_missing", "date_semantics_old", "date_semantics_v1",
    "execution_missing", "execution_unstamped", "execution_bad_hash", "recent_valid", "recent_end_mismatch", "post_training_oos",
    "recent_overlap_valid", "recent_overlap_unmarked",
    "missing_replay_days", "shifted_first_plan_day",
    "same_snapshot_generation", "changed_snapshot_generation", "missing_snapshot_end_stock",
    "conflicting_snapshot_receipt", "missing_request_snapshot_receipt",
    "missing_cost_snapshot", "commission_drift", "slippage_drift", "cost_model_drift",
    "sector_result_drift", "sector_request_missing", "market_request_drift", "market_request_missing",
    "report_identity_missing", "report_content_changed",
    "finalized_report_original", "finalized_report_replaced", "finalized_report_other_path",
    "finalized_report_binding_missing",
])
def test_formal_repeat_resume_loads_verified_seed1_without_mutating_source_run(tmp_path: Path, monkeypatch, tamper: str) -> None:
    from datetime import date, timedelta

    from tools import rl_training_schedule_batch_helpers as helpers
    from zservices.training import rl_training_runtime_eval_flow_helpers as evaluation

    monkeypatch.chdir(tmp_path)
    run_id = "rl_trend_seed1"
    run_dir = tmp_path / "runtime_data" / "training_runs" / run_id
    compare_dir = run_dir / "policy_raw_compare" / "recheck_20260817"
    compare_dir.mkdir(parents=True)
    frozen_path = tmp_path / "runtime_data" / "tmp" / "frozen.json"
    frozen_path.parent.mkdir(parents=True, exist_ok=True)
    incumbent = {
        "artifact_id": "trend-incumbent",
        "manifest_path": "/app/runtime_data/training_runs/trend_incumbent/manifest.json",
    }
    registry = {"incumbents": {"trend": incumbent}}
    frozen_path.write_text(json.dumps(registry), encoding="utf-8")
    current_path = tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json"
    current_path.write_text(json.dumps(registry), encoding="utf-8")
    selection_path = run_dir / "selection_symbols.json"
    selection_path.write_text(
        json.dumps(
            {
                "run_id": run_id,
                "trader_type": "trend",
                "as_of_date": "2026-08-14",
                "training_symbol_holdout_scope": "all_training_stages_v1",
            }
        ),
        encoding="utf-8",
    )
    recent_overlap = tamper in {"recent_overlap_valid", "recent_overlap_unmarked"}
    first_execution_day = date(2026, 8, 13) if recent_overlap else date(2026, 8, 17)
    days = [str(first_execution_day + timedelta(days=i)) for i in range(35)
            if (first_execution_day + timedelta(days=i)).weekday() < 5]
    replay_days = ["2026-08-12" if recent_overlap else "2026-08-14", *days]
    monkeypatch.setattr(
        evaluation, "_resolve_formal_reference_trading_days",
        lambda *, as_of_date, horizon_days: replay_days[-horizon_days:] if as_of_date == days[-1] else [],
    )
    request = {
        "run_id": run_id,
        "trader_type": "trend",
        "artifact_id": "trend-seed1",
        "as_of_date": days[-1],
        "artifact_as_of_date": "2026-08-14",
        "training_as_of_date": "2026-08-14",
        "evaluation_end_date": days[-1],
        "evaluation_window_start": days[0],
        "evaluation_window_end": days[-1],
        "evaluation_trading_days": days,
        "replay_trading_days": list(replay_days),
        "replay_preroll_date": replay_days[0],
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": {
            "freshness_status": "ok",
            "preflight_status": "success",
            "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
            "latest_mature_trading_day": days[-1],
            "evaluation_end": days[-1],
            "evaluation_window_start": days[0],
            "training_as_of_date": "2026-08-14",
            "trading_day_lag": 0,
            "max_trading_day_lag": 3,
            "calendar_trading_days": [days[-1]],
            "selection_policy": "pre_registered_single_candidate",
        },
    }
    request_path = compare_dir / "policy_raw_compare_request.json"
    request_path.write_text(json.dumps(request), encoding="utf-8")
    result = {
        "status": "ready",
        "winner": "challenger",
        "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
        "shared_execution_condition_identity": _shared_execution_identity(),
        "bound_market_env": _bound_market_env_identity(),
        "sector_calibration": _sector_calibration_identity(),
        "promotion_metric_scope": "recent_fair25d",
        "promotion_metric_scope_facts": request["promotion_metric_scope_facts"],
        "request_path": str(request_path.as_posix()),
        "request_sha256": helpers._json_sha256(request),
        "challenger_artifact_id": "trend-seed1",
        "incumbent_artifact_id": "trend-incumbent",
        "compare_window_start": days[0],
        "compare_window_end": days[-1],
        "compare_summary": {
            "window_start": days[0],
            "window_end": days[-1],
            "promotion_metric_scope": "recent_fair25d",
        },
        "evaluation_snapshot_input_receipt": _snapshot_input_receipt(start="2026-07-10", end=days[-1]),
        "account_seed_content_digest": "account-seed-v1",
        "selector_snapshot_content_digest": "selector-snapshot-v1",
        "account_seed_contract_version": POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION,
        "rolling_research_account_evidence": {
            "status": "ok",
            "semantics_version": "account_epoch_events_continuous_t1_v1",
            "effective_execution_day_count": 25,
            "continuity_contract_digest": "continuity-v1",
        },
    }
    live_snapshot_cases = {"same_snapshot_generation", "changed_snapshot_generation", "missing_snapshot_end_stock"}
    cost_drift = {"commission_drift": "commission", "slippage_drift": "slippage", "cost_model_drift": "model_id"}
    execution = result["shared_execution_condition_identity"]
    costs = {"commission": execution["commission"], "slippage": execution["slippage"],
             "model_id": execution["cost_model_id"]}
    if tamper in cost_drift:
        key = cost_drift[tamper]
        costs[key] = "different_cost_model" if key == "model_id" else 0.005
    if tamper != "missing_cost_snapshot":
        request["evaluation_cost_model_snapshot"] = costs
    if tamper != "missing_request_snapshot_receipt" and tamper not in live_snapshot_cases:
        request["evaluation_snapshot_input_receipt"] = result["evaluation_snapshot_input_receipt"]
    if tamper == "conflicting_snapshot_receipt":
        result["evaluation_snapshot_input_receipt"] = _snapshot_input_receipt(
            start="2026-07-10", end=days[-1], generation="another-generation",
        )
    if tamper != "sector_request_missing":
        request["sector_calibration"] = _sector_calibration_identity()
    if tamper == "sector_result_drift":
        result["sector_calibration"]["incumbent"]["trend"]["heat_strength_high"] = 0.25
    if tamper != "market_request_missing":
        request["bound_market_env"] = _bound_market_env_identity("stable" if tamper == "market_request_drift" else "trend")
    request_path.write_text(json.dumps(request), encoding="utf-8")
    result["request_sha256"] = helpers._json_sha256(request)
    if tamper in live_snapshot_cases:
        from config.path_manager import get_path_manager
        from zservices.data.trad_data_snapshot_runtime import SNAPSHOT_GENERATION_MARKER_NAME
        from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_snapshot_input_receipt

        monkeypatch.setenv("SCHEDULER_EXECUTION_LANE", "research_iofast")
        monkeypatch.setattr(get_path_manager(), "get_data_dir", lambda *_args: tmp_path)
        marker_path = tmp_path / SNAPSHOT_GENERATION_MARKER_NAME
        end_ymd = days[-1].replace("-", "")
        stock_path = tmp_path / f"raw/stock/stock_daily/daily/{end_ymd}_stock_daily.csv"
        index_path = tmp_path / f"raw/index/daily/{end_ymd}_index_daily.csv"
        for daily_path in (stock_path, index_path):
            daily_path.parent.mkdir(parents=True)
            daily_path.write_text(f"trade_date\n{end_ymd}\n", encoding="utf-8")
        marker = {
            "schema_version": "trad_data_snapshot_generation_v1", "status": "ready",
            "generation_id": "seed1", "required_end_ymd": end_ymd,
        }
        marker_path.write_text(json.dumps(marker), encoding="utf-8")
        request.update({"start_date": "2026-07-10", "end_date": days[-1]})
        result["evaluation_snapshot_input_receipt"] = bind_policy_raw_snapshot_input_receipt(
            request_path=request_path, request_payload=request,
        )
        result["request_sha256"] = helpers._json_sha256(request)
        if tamper == "changed_snapshot_generation":
            marker_path.write_text(json.dumps({**marker, "generation_id": "later"}), encoding="utf-8")
        elif tamper == "missing_snapshot_end_stock":
            stock_path.unlink()
    if tamper in {"recent_valid", "recent_end_mismatch"}:
        facts_end = days[-1] if tamper == "recent_valid" else days[-2]
        facts = {
            "freshness_status": "ok",
            "preflight_status": "success",
            "freshness_source": "recent_fair25d_preflight.latest_complete_trade_date",
            "latest_mature_trading_day": days[-1],
            "evaluation_end": facts_end,
            "evaluation_window_start": days[0],
            "training_as_of_date": "2026-08-14",
            "trading_day_lag": 0 if facts_end == days[-1] else 1,
            "max_trading_day_lag": 3,
            "calendar_trading_days": [facts_end, days[-1]] if facts_end != days[-1] else [days[-1]],
            "selection_policy": "pre_registered_single_candidate",
        }
        request["promotion_metric_scope"] = "recent_fair25d"
        request["promotion_metric_scope_facts"] = facts
        result["promotion_metric_scope"] = "recent_fair25d"
        result["promotion_metric_scope_facts"] = facts
        result["request_sha256"] = helpers._json_sha256(request)
        request_path.write_text(json.dumps(request), encoding="utf-8")
    elif tamper == "post_training_oos":
        request["promotion_metric_scope"] = "post_training_oos"
        result["promotion_metric_scope"] = "post_training_oos"
        result["compare_summary"]["promotion_metric_scope"] = "post_training_oos"
        result["request_sha256"] = helpers._json_sha256(request)
        request_path.write_text(json.dumps(request), encoding="utf-8")
    _bind_temporal_compare_fixture(result, cutoff="2026-08-14")
    if recent_overlap:
        if tamper == "recent_overlap_valid":
            result["promotion_metric_scope_facts"]["temporal_status"] = "research_current_overlap"
        request["promotion_metric_scope_facts"] = result["promotion_metric_scope_facts"]
        result["request_sha256"] = helpers._json_sha256(request)
        request_path.write_text(json.dumps(request), encoding="utf-8")
    result_path = compare_dir / "policy_raw_compare_result.json"
    if tamper == "date_semantics_missing":
        result.pop("rl_serving_date_semantics")
    elif tamper == "date_semantics_old":
        result["rl_serving_date_semantics"] = "first_window_v0"
    elif tamper == "date_semantics_v1":
        result["rl_serving_date_semantics"] = "as_of_aligned_latest_window_v1"
    elif tamper == "execution_missing":
        result.pop("shared_execution_condition_identity")
    elif tamper == "execution_unstamped":
        result["shared_execution_condition_identity"].pop("content_digest")
    elif tamper == "execution_bad_hash":
        result["shared_execution_condition_identity"]["content_digest"] = "0" * 64
    result_path.write_text(json.dumps(result), encoding="utf-8")
    original_compare = {
        "compare_window_start": "2026-07-13",
        "compare_window_end": "2026-08-14",
    }
    _bind_temporal_compare_fixture(original_compare, cutoff="2026-08-14")
    seed1_market_env_version = "seed1-bound-market-env"
    metadata = {
        "schedule_mode": "formal",
        "as_of_date": "2026-08-14",
        "candidate_snapshot_as_of_date": "2026-08-14",
        "training_release_lane": "research_only" if tamper == "lane" else "formal_challenger",
        "observation_profile": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "observation_schema_version": RL_OBSERVATION_SCHEMA_VERSION_FORMAL,
        "repeat_group_id": "old-batch:trend:formal",
        "repeat_index": 1,
        "repeat_total": 2,
        "seed": 42,
        "registry_write_applied": False,
        "frozen_incumbent_registry_path": frozen_path.as_posix(),
        "frozen_incumbent_registry_batch_id": "old-batch",
        "selection_artifact_path": selection_path.as_posix(),
        "training_symbol_holdout_scope": "all_training_stages_v1",
        "promotion_decision": {"incumbent_artifact_id": "trend-incumbent"},
        "compare_summary": original_compare["compare_summary"],
        "repeat_seed_stride": 1,
        "stage1_timesteps": 1234,
        "market_env_model_version_id": seed1_market_env_version,
        "prepared_training_data_identity": {
            "market_env_bound_input": {"model_version_id": seed1_market_env_version},
        },
        "training_policy_config_snapshot": _training_policy_snapshot(),
        "training_risk_config_snapshot": _shared_execution_identity()["evaluation_risk_config_snapshot"],
        "formal_candidate_snapshot_binding": {"status": "required", "candidate_snapshot_path": "frozen-candidate.json", "expected_stock_selector_version_id": "frozen-selector", "source_snapshot_root": "frozen-history"},
        "candidate_snapshot_path": "frozen-candidate.json",
        "expected_candidate_stock_selector_version_id": "frozen-selector",
    }
    artifact_stage: dict[str, object] | list[object] = {"artifact_id": "trend-seed1"}
    if tamper == "artifact_missing":
        artifact_stage = {}
    elif tamper == "artifact_malformed":
        artifact_stage = []
    elif tamper in {"artifact_nonstr", "artifact_blank"}:
        artifact_stage = {"artifact_id": 123 if tamper == "artifact_nonstr" else " "}
    source_stages: object = [] if tamper == "artifact_stages_malformed" else {"artifact": artifact_stage}
    if tamper in {"artifact_missing", "artifact_malformed"}:
        # An annotation cannot replace the actual completed artifact stage.
        metadata["artifact_id"] = "trend-seed1"
    (run_dir / "manifest.json").write_text(
        json.dumps(
            {
                "run_id": run_id,
                "status": "completed",
                "trader_type": "trend",
                "as_of_date": "2026-08-14",
                "metadata": metadata,
                "stages": source_stages,
                "selection": {},
                "metrics": {},
            }
        ),
        encoding="utf-8",
    )

    if tamper.startswith("artifact_"):
        if tamper in {"artifact_nonstr", "artifact_blank"}:
            request["artifact_id"] = result["challenger_artifact_id"] = "123" if tamper == "artifact_nonstr" else " "
        elif tamper == "artifact_mismatch":
            request["artifact_id"] = "unrelated-candidate"
            result["challenger_artifact_id"] = "unrelated-candidate"
        elif tamper == "artifact_request_mismatch":
            request["artifact_id"] = "unrelated-candidate"
        elif tamper == "artifact_result_mismatch":
            result["challenger_artifact_id"] = "unrelated-candidate"
        result["request_sha256"] = helpers._json_sha256(request)
        request_path.write_text(json.dumps(request), encoding="utf-8")
        result_path.write_text(json.dumps(result), encoding="utf-8")
    if tamper in {"cutoff", "end", "overlap", "digest"}:
        if tamper == "cutoff":
            request["training_as_of_date"] = "2026-08-15"
        elif tamper == "end":
            request["as_of_date"] = "2026-09-21"
        elif tamper == "overlap":
            days[0] = "2026-08-14"
        if tamper != "digest":
            result["request_sha256"] = helpers._json_sha256(request)
        else:
            result["request_sha256"] = "wrong"
        request_path.write_text(json.dumps(request), encoding="utf-8")
        result_path.write_text(json.dumps(result), encoding="utf-8")
    if tamper in {"missing_replay_days", "shifted_first_plan_day"}:
        if tamper == "missing_replay_days":
            request.pop("replay_trading_days")
        else:
            request["replay_preroll_date"] = "2026-08-13"
            request["replay_trading_days"][0] = "2026-08-13"
        result["request_sha256"] = helpers._json_sha256(request)
        request_path.write_text(json.dumps(request), encoding="utf-8")
        result_path.write_text(json.dumps(result), encoding="utf-8")
    # Persist the comparison through the same writer used when seed 1 completes.
    written_compare = evaluation._persist_policy_raw_compare_result(request_path=request_path, outcome=result)
    if tamper != "finalized_report_binding_missing":
        manifest_path = run_dir / "manifest.json"
        finished = json.loads(manifest_path.read_text(encoding="utf-8"))
        finished["metadata"]["promotion_decision"]["policy_raw_compare"] = written_compare
        manifest_path.write_text(json.dumps(finished), encoding="utf-8")
    if tamper == "finalized_report_replaced":
        replacement = evaluation._persist_policy_raw_compare_result(
            request_path=request_path, outcome={**result, "compare_reason": "different evaluation"},
        )
        assert replacement["report_content_digest"] != written_compare["report_content_digest"]
        replaced = json.loads(result_path.read_text(encoding="utf-8"))
        assert evaluation._validate_policy_raw_compare_report_identity(replaced)["status"] == "ok"
    elif tamper == "finalized_report_other_path":
        copy_dir = compare_dir.parent / "another_result"
        copy_dir.mkdir()
        same_report = result_path.read_bytes()
        result_path = copy_dir / result_path.name
        result_path.write_bytes(same_report)
    if tamper in {"digest", "report_identity_missing", "report_content_changed"}:
        written_result = json.loads(result_path.read_text(encoding="utf-8"))
        if tamper == "digest":
            written_result["request_sha256"] = "wrong"
        elif tamper == "report_identity_missing":
            written_result.pop("report_identity")
        else:
            written_result["profitability_after_fee"] = 0.12345
        result_path.write_text(json.dumps(written_result), encoding="utf-8")
    if tamper.startswith("finalized_report_"):
        from tools.run_rl_training_from_schedule import _build_parser

        args = _build_parser().parse_args([
            "--mode", "formal",
            "--trader-types", "trend",
            "--seed", "42",
            "--resume-formal-repeat-run-id", run_id,
            "--resume-formal-repeat-policy-raw-result-path", result_path.as_posix(),
        ])
    else:
        args = _build_args(
            resume_formal_repeat_run_id=run_id,
            resume_formal_repeat_policy_raw_result_path=result_path.as_posix(),
            mode="formal", max_parallel_traders=1,
        )
    if tamper.startswith("cli:"):
        field = tamper.removeprefix("cli:")
        setattr(args, field, True if field in {"force_disable_fundamental", "new_standard_precheck"} else "changed")
    before = {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()}
    if tamper == "recent_overlap_unmarked":
        with pytest.raises(ValueError, match="formal_repeat_resume_recent_fair25d_freshness_invalid"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"finalized_report_replaced", "finalized_report_other_path", "finalized_report_binding_missing"}:
        reason = "binding_missing" if tamper == "finalized_report_binding_missing" else "changed"
        with pytest.raises(ValueError, match=f"formal_repeat_resume_finalized_report_{reason}"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"report_identity_missing", "report_content_changed"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_report_identity_invalid"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"sector_result_drift", "sector_request_missing"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_sector_calibration_identity_mismatch"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"market_request_drift", "market_request_missing"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_bound_market_env_identity_mismatch"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"missing_replay_days", "shifted_first_plan_day"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_evaluation_dates_invalid"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper == "missing_cost_snapshot" or tamper in cost_drift:
        with pytest.raises(ValueError, match="formal_repeat_resume_cost_model_snapshot_mismatch"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper in {"conflicting_snapshot_receipt", "missing_request_snapshot_receipt"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_snapshot_receipt_mismatch"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    if tamper.startswith("artifact_") or tamper in {"cutoff", "end", "overlap", "digest", "lane", "date_semantics_missing", "date_semantics_old", "date_semantics_v1", "execution_missing", "execution_unstamped", "execution_bad_hash", "recent_end_mismatch", "post_training_oos"}:
        with pytest.raises(ValueError, match="formal_repeat_resume_artifact_identity_mismatch" if tamper.startswith("artifact_") else "formal_repeat_resume_"):
            helpers._load_formal_repeat_resume_context(args=args, mode="formal", traders=["trend"])
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    out = helpers._load_formal_repeat_resume_context(
        args=args,
        mode="formal",
        traders=["trend"],
    )

    assert out["run_id"] == run_id
    assert out["primary_result"]["artifact_id"] == "trend-seed1"
    assert out["repeat_group_id"] == "old-batch:trend:formal"
    assert out["primary_result"]["policy_raw_compare"]["winner"] == "challenger"
    assert out["primary_result"]["policy_raw_compare"]["rl_serving_date_semantics"] == RL_SERVING_DATE_SEMANTICS
    assert out["policy_raw_request_sha256"] == result["request_sha256"]
    results = {"results_by_trader_type": {}}
    if tamper.startswith(("cli:", "schedule:")):
        with pytest.raises(ValueError, match="formal_repeat_resume_"):
            _prepare_trader_plan_contexts(
                sched={"trend": {}, "__schedule_meta__": {tamper.removeprefix("schedule:"): True}
                       if tamper.startswith("schedule:") else {}},
                args=args, mode="formal", bid="new-resume",
                as_of_date="2026-08-14", traders=["trend"], reuse_selection_map={},
                compare_baseline_map={}, results=results,
            )
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    preflight_inputs = {}
    def capture_preflight(**kwargs):
        preflight_inputs.update(kwargs)
        return {}, None
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", capture_preflight)
    args.as_of_date = ""
    current_schedule = {
        "trend": {
            "formal_repeat_runs": 2,
            "stage1_timesteps": 9999,
            "market_env_model_version_id": "newer-market-env",
        },
    }
    helpers._resolve_batch_input_context(
        args=args, sched=current_schedule, sched_path=Path("schedule.json"),
        traders=["trend"], batch_id="new-resume",
    )
    assert preflight_inputs["sched"]["trend"]["stage1_timesteps"] == 1234
    assert preflight_inputs["sched"]["trend"]["market_env_model_version_id"] == seed1_market_env_version
    assert preflight_inputs["as_of_date"] == "2026-08-14"
    contexts = _prepare_trader_plan_contexts(
        sched=current_schedule, args=args,
        mode="formal", bid="new-resume", as_of_date="2026-08-14",
        traders=["trend"], reuse_selection_map={}, compare_baseline_map={}, results=results,
    )
    calls = []
    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    monkeypatch.setattr(helpers, "build_repeat_candidate_report_from_training_result", lambda **kwargs: {"selection_artifact_path": str(selection_path), "selection_reuse_run_id": run_id})
    monkeypatch.setattr(helpers, "_write_style_divergence_for_batch", lambda **kwargs: None)
    def fake_runtime(**kwargs):
        from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_risk_config_snapshot
        config, snapshot = _resolve_training_risk_config_snapshot(meta=kwargs["extra_metadata"])
        assert config == metadata["training_risk_config_snapshot"]["config"]
        assert snapshot == metadata["training_risk_config_snapshot"]
        from zservices.training.rl_training_runtime_training_flow_helpers import _resolve_training_policy_config_snapshot
        policy, policy_snapshot = _resolve_training_policy_config_snapshot(meta=kwargs["extra_metadata"])
        assert policy == metadata["training_policy_config_snapshot"]["config"]
        assert policy_snapshot == metadata["training_policy_config_snapshot"]
        calls.append(kwargs["extra_metadata"])
        return {"success": True, "run_id": "seed2", "promotion_decision": {"promoted": False}}
    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", fake_runtime)
    if tamper in {"changed_snapshot_generation", "missing_snapshot_end_stock"}:
        expected_error = (
            "policy_raw_snapshot_generation_changed_recheck_required" if tamper == "changed_snapshot_generation"
            else "policy_raw_snapshot_generation_coverage_missing"
        )
        with pytest.raises(ValueError, match=expected_error):
            helpers._run_serial_trader_training_batches(
                traders=["trend"], trader_plan_contexts=contexts, args=args,
                results=results, write_results=lambda: None,
            )
        assert not calls
        assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before
        return
    helpers._run_serial_trader_training_batches(
        traders=["trend"], trader_plan_contexts=contexts, args=args,
        results=results, write_results=lambda: None,
    )
    assert len(calls) == 1
    seed2 = calls[0]
    assert seed2["as_of_date"] == "2026-08-14"
    assert seed2["seed"] == 43
    assert seed2["evaluation_end_date"] == days[-1]
    assert seed2["evaluation_trading_days"] == days
    assert seed2["formal_candidate_snapshot_binding"] == metadata["formal_candidate_snapshot_binding"]
    assert seed2["frozen_incumbent_registry_path"] == str(frozen_path)
    assert seed2["repeat_group_id"] == "old-batch:trend:formal"
    assert seed2["selection_artifact_path"] == str(selection_path)
    assert seed2["stage1_timesteps"] == 1234
    assert seed2["market_env_model_version_id"] == seed1_market_env_version
    from zservices.training.rl_training_runtime_schedule import _resolve_formal_temporal_oos_status
    from zservices.training.rl_training_runtime_training_flow_helpers import resolve_formal_repeat_market_env_version

    assert resolve_formal_repeat_market_env_version(meta=seed2) == seed1_market_env_version

    prior = _as_str_object_dict(seed2["relative_cross_seed_prior"])
    persisted_prior = _as_str_object_dict(json.loads(json.dumps(prior)))
    prior_summary = _as_str_object_dict(persisted_prior["challenger_compare_summary"])
    prior_compare = _as_str_object_dict(persisted_prior["policy_raw_compare"])
    assert prior_summary == result["compare_summary"]
    assert _resolve_formal_temporal_oos_status(
        prior_summary, training_as_of_date="2026-08-14", policy_raw_compare=prior_compare,
    ) == ("research_current_overlap" if recent_overlap else "ok")
    assert contexts["trend"]["meta"]["formal_candidate_snapshot_binding"] == metadata["formal_candidate_snapshot_binding"]
    assert contexts["trend"]["planned"]["meta"]["candidate_snapshot_path"] == "frozen-candidate.json"
    assert {p: p.read_bytes() for p in run_dir.rglob("*") if p.is_file()} == before


def test_build_parallel_child_command_propagates_allow_diagnostic_schedule() -> None:
    args = _build_args(allow_diagnostic_schedule=True)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diag_schedule.json"),
        as_of_date="2026-03-22",
        mode="formal",
    )

    assert "--allow-diagnostic-schedule" in out


def test_build_parallel_child_command_propagates_new_standard_precheck() -> None:
    args = _build_args()
    args.new_standard_precheck = True

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-03-22",
        mode="smoke",
    )

    assert "--new-standard-precheck" in out


def test_build_parallel_child_command_propagates_explicit_pool_limits() -> None:
    args = _build_args(max_broad_symbols=24, max_fine_symbols=48)

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-07-10",
        mode="formal",
    )

    assert out[out.index("--max-broad-symbols") + 1] == "24"
    assert out[out.index("--max-fine-symbols") + 1] == "48"


def test_build_parallel_child_command_propagates_research_action_space_family() -> None:
    args = _build_args(research_action_space_family="bucketed_target_position")

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-10",
        mode="smoke",
    )

    assert out[out.index("--research-action-space-family") + 1] == "bucketed_target_position"


def test_build_parallel_child_command_propagates_research_projection_mode() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1",
        allow_retired_research_projection_replay=True,
    )

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-10",
        mode="smoke",
    )

    assert out[out.index("--buy-execution-projection-mode") + 1] == (
        "research_lot_floor_projection_candidate_v1"
    )
    assert "--allow-retired-research-projection-replay" in out


def test_retired_research_projection_requires_explicit_replay_opt_in() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1"
    )
    with pytest.raises(
        ValueError,
        match="retired_research_projection_requires_explicit_replay_opt_in",
    ):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={"formal_repeat_runs": 1},
            args=args,
            mode="smoke",
            batch_id="smoke_retired_projection_rejected",
            as_of_date="2026-07-10",
            reuse_selection_map={},
            compare_baseline_map={},
        )


def test_projection_mode_override_is_research_only() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_lot_floor_projection_candidate_v1",
        allow_retired_research_projection_replay=True,
    )
    with pytest.raises(
        ValueError,
        match="buy_execution_projection_mode_requires_research_only_schedule",
    ):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={"formal_repeat_runs": 1},
            args=args,
            mode="formal",
            batch_id="formal_projection_rejected",
            as_of_date="2026-07-10",
            reuse_selection_map={},
            compare_baseline_map={},
        )

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_projection_allowed",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )
    assert meta["buy_execution_projection_mode"] == (
        "research_lot_floor_projection_candidate_v1"
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False


def test_risk_reserve_projection_mode_override_is_research_only() -> None:
    args = _build_args(
        buy_execution_projection_mode="risk_reserve_shared_projection_candidate_v1"
    )
    with pytest.raises(
        ValueError,
        match="buy_execution_projection_mode_requires_research_only_schedule",
    ):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={"formal_repeat_runs": 1},
            args=args,
            mode="formal",
            batch_id="formal_risk_reserve_projection_rejected",
            as_of_date="2026-07-10",
            reuse_selection_map={},
            compare_baseline_map={},
        )

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_risk_reserve_projection_allowed",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )
    assert meta["buy_execution_projection_mode"] == (
        "risk_reserve_shared_projection_candidate_v1"
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False


def test_budget_lot_priority_projection_mode_override_is_research_only() -> None:
    args = _build_args(
        buy_execution_projection_mode="research_budget_lot_priority_projection_candidate_v1",
        allow_retired_research_projection_replay=True,
    )
    with pytest.raises(
        ValueError,
        match="buy_execution_projection_mode_requires_research_only_schedule",
    ):
        _build_trader_plan_context(
            trader_type="stable",
            cfg={"formal_repeat_runs": 1},
            args=args,
            mode="formal",
            batch_id="formal_budget_lot_priority_rejected",
            as_of_date="2026-07-10",
            reuse_selection_map={},
            compare_baseline_map={},
        )

    meta, _planned, _repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_budget_lot_priority_allowed",
        as_of_date="2026-07-10",
        reuse_selection_map={},
        compare_baseline_map={},
    )
    assert meta["buy_execution_projection_mode"] == (
        "research_budget_lot_priority_projection_candidate_v1"
    )
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False


def test_build_parallel_child_command_propagates_research_action_mean_init() -> None:
    args = _build_args(
        research_continuous_action_mean_init=0.25,
        research_continuous_action_log_std_init=-1.3862943611198906,
    )

    out = _build_parallel_child_command(
        args=args,
        sched_path=Path("runtime_data/tmp/diagnostic_schedule.json"),
        as_of_date="2026-07-28",
        mode="smoke",
    )

    assert out[out.index("--research-continuous-action-mean-init") + 1] == "0.25"
    assert float(
        out[out.index("--research-continuous-action-log-std-init") + 1]
    ) == -1.3862943611198906


def test_research_algorithm_seed_forces_single_research_run_and_propagates() -> None:
    args = _build_args(
        research_algorithm_seed=43,
        reuse_selection_from_run_id="stable=source_run",
    )
    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 2},
        args=args,
        mode="formal",
        batch_id="seed_isolation",
        as_of_date="2026-08-19",
        reuse_selection_map={"stable": "source_run"},
        compare_baseline_map={},
    )
    command = _build_parallel_child_command(
        args=args,
        sched_path=Path("config/training_schedule.json"),
        as_of_date="2026-08-19",
        mode="formal",
    )

    assert meta["research_algorithm_seed"] == 43
    assert meta["training_release_lane"] == "research_only"
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert meta["selection_reuse_required"] is True
    assert len(repeat_plan) == 1
    assert command[command.index("--research-algorithm-seed") + 1] == "43"


def test_smoke_training_context_is_research_isolated() -> None:
    args = _build_args()

    meta, _planned, repeat_plan = _build_trader_plan_context(
        trader_type="stable",
        cfg={"formal_repeat_runs": 1},
        args=args,
        mode="smoke",
        batch_id="smoke_isolation",
        as_of_date="2026-08-19",
        reuse_selection_map={},
        compare_baseline_map={},
    )

    assert meta["training_release_lane"] == "research_only"
    assert meta["research_only"] is True
    assert meta["registry_write_enabled"] is False
    assert meta["disable_incumbent_continue"] is True
    assert meta["runtime_dir"].endswith("runtime_data/research/rl_training_batches/smoke_isolation/stable")
    assert repeat_plan[0]["extra_metadata"]["runtime_dir"] == meta["runtime_dir"]


def test_research_batch_runtime_uses_supplied_output_root(tmp_path: Path) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    args = Namespace(
        dry_run=False,
        inner_child_run=False,
        device="cpu",
        seed=42,
        max_parallel_traders=1,
    )
    isolated_root = tmp_path / "runtime_data" / "research" / "rl_training_batches" / "batch-1" / "batch"
    out = helpers._initialize_training_batch_runtime(
        mode="smoke",
        bid="batch-1",
        as_of_date="2026-08-19",
        args=args,
        traders=["stable"],
        training_preflight={"status": "ready"},
        publish_last=False,
        output_dir=isolated_root,
    )

    assert out["out_path"] == isolated_root / "batch-1.json"
    assert out["results"]["last_path"] == ""
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_batch").exists()


def test_build_active_task_payload_from_parallel_event_marks_remaining_wave_traders_active() -> None:
    out = _build_active_task_payload_from_parallel_event(
        event={
            "event": "trader_completed",
            "wave_index": 1,
            "wave_traders": ["stable", "trend"],
            "completed_traders": ["stable"],
            "remaining_traders": ["trend", "opportunistic"],
            "trader": "stable",
            "returncode": 0,
            "effective_max_parallel_traders": 2,
        },
        total_traders=["stable", "trend", "opportunistic", "explorer"],
    )

    assert out["completed_units"] == 1
    assert out["active_traders"] == ["trend"]
    assert out["last_event"] == "trader_completed"
    assert out["effective_max_parallel_traders"] == 2


def test_main_parallel_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000},'
            '"trend":{"window_days":730,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":50000,"stage2_timesteps":20000}}\n'
        ),
        encoding="utf-8",
    )
    _write_test_incumbent_registry(tmp_path, ["stable", "trend"])

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {
            "ready": True,
            "status": "ready",
            "effective_source": "cache_hit",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "wave_started",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": [],
                "remaining_traders": ["stable", "trend"],
                "effective_max_parallel_traders": 2,
            }
        )
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
                "trend": {"returncode": 0, "wall_seconds": 1.0, "command": ["python"]},
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(upserts) >= 3
    payload = _as_str_object_dict(upserts[0].get("payload"))
    assert payload["last_event"] == "batch_started"
    assert payload["progress_pct"] == 0.0
    assert payload["eta_seconds"] is None
    assert payload["targets"] == ["stable", "trend"]
    detail = _as_str_object_dict(payload.get("last_event_detail"))
    summary = _as_str_object_dict(detail.get("training_preflight_summary"))
    assert summary["index_daily_status"] == "ready"
    assert summary["market_env_ready"] is True
    assert summary["market_env_effective_source"] == "cache_hit"
    assert summary["ohlcv_prewarm_status"] == "ready"
    assert summary["ohlcv_prewarm_requested_symbols"] == 240
    assert summary["ohlcv_prewarm_loaded_symbols"] == 235
    wave_started_payload = _as_str_object_dict(upserts[1].get("payload"))
    assert wave_started_payload["last_event"] == "wave_started"
    assert wave_started_payload["active_traders"] == ["stable", "trend"]
    assert wave_started_payload["effective_max_parallel_traders"] == 2
    trader_completed_payload = _as_str_object_dict(upserts[2].get("payload"))
    assert trader_completed_payload["last_event"] == "trader_completed"
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == ["trend"]
    assert len(removes) == 1


def test_main_parallel_child_failure_marks_batch_failed(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":730,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    child_batch_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch" / "child_stable.json"
    child_batch_path.parent.mkdir(parents=True, exist_ok=True)
    child_batch_path.write_text(
        json.dumps(
            {
                "batch_id": "child_stable",
                "results_by_trader_type": {
                    "stable": {
                        "status": "done",
                        "result": {"run_id": "rl_stable_child"},
                    }
                },
            },
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_run_trader_batches(**kwargs):
        callback = kwargs.get("progress_callback")
        assert callback is not None
        callback(
            {
                "event": "trader_completed",
                "wave_index": 1,
                "wave_traders": ["stable", "trend"],
                "completed_traders": ["stable"],
                "remaining_traders": ["trend"],
                "trader": "stable",
                "returncode": 0,
                "wall_seconds": 1.0,
                "effective_max_parallel_traders": 2,
            }
        )
        return {
            "requested_max_parallel_traders": 2,
            "effective_max_parallel_traders": 2,
            "serial_fallback": False,
            "wave_count": 1,
            "waves": [{"traders": ["stable", "trend"]}],
            "clean_after": True,
            "preflight_before": [],
            "preflight_after": [],
            "results_by_trader": {
                "stable": {
                    "returncode": 0,
                    "wall_seconds": 1.0,
                    "command": ["python"],
                    "stdout": json.dumps(
                        {
                            "status": "success",
                            "batch_id": "child_stable",
                            "result_path": child_batch_path.as_posix(),
                        },
                        ensure_ascii=False,
                    ),
                },
                "trend": {
                    "returncode": 7,
                    "wall_seconds": 2.0,
                    "command": ["python"],
                    "stderr": "training child failed",
                },
            },
        }

    monkeypatch.setattr(mod, "run_trader_batches", _fake_run_trader_batches)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "2",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    parent_batches = [
        path for path in batch_files if json.loads(path.read_text(encoding="utf-8")).get("batch_id") != "child_stable"
    ]
    assert len(parent_batches) == 1
    payload = json.loads(parent_batches[0].read_text(encoding="utf-8"))
    assert payload["status"] == "failed"
    assert payload["reason"] == "child_batch_failed"
    assert "cloud_review_training_post_eval" not in payload
    assert payload["results_by_trader_type"]["stable"]["status"] == "done"
    assert payload["results_by_trader_type"]["trend"]["status"] == "failed"
    assert payload["results_by_trader_type"]["trend"]["failure_reason"] == "child_process_returncode_7"
    assert payload["results_by_trader_type"]["trend"]["error"] == "training child failed"

    child_batches = payload["execution"]["child_batches"]
    assert child_batches[0]["trader"] == "stable"
    assert child_batches[0]["child_batch_id"] == "child_stable"
    assert child_batches[1]["trader"] == "trend"
    assert child_batches[1]["returncode"] == 7
    assert child_batches[1]["stderr"] == "training child failed"
    assert child_batches[1]["failure_reason"] == "child_process_returncode_7"

    last_payload = json.loads(
        (tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json").read_text(encoding="utf-8")
    )
    assert last_payload["batch_id"] == payload["batch_id"]
    assert last_payload["status"] == "failed"
    assert last_payload["reason"] == "child_batch_failed"
    assert last_payload["_pointer_kind"] == "latest_pointer"
    assert last_payload["_pointer_scope"] == "rl_training_batch"
    assert last_payload["_pointer_target_id"] == payload["batch_id"]
    assert last_payload["_pointer_target_path"].endswith(".json")


def test_main_serial_parent_publishes_live_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": f"rl_{kwargs['trader_type']}_test_1",
            "manifest_path": f"runtime_data/training_runs/rl_{kwargs['trader_type']}_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable,trend",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    batch_started_payload = events[0]
    assert batch_started_payload["last_event"] == "batch_started"
    stable_started_payload = events[1]
    assert stable_started_payload["last_event"] == "trader_started"
    assert stable_started_payload["active_traders"] == ["stable"]
    assert stable_started_payload["completed_units"] == 0
    stable_repeat_started_payload = events[2]
    assert stable_repeat_started_payload["last_event"] == "repeat_started"
    stable_completed_payload = events[4]
    assert stable_completed_payload["last_event"] == "trader_completed"
    assert stable_completed_payload["active_traders"] == ["trend"]
    assert stable_completed_payload["completed_units"] == 1
    trend_completed_payload = events[8]
    assert trend_completed_payload["last_event"] == "trader_completed"
    assert trend_completed_payload["active_traders"] == []
    assert trend_completed_payload["completed_units"] == 2
    assert len(removes) == 1


def test_run_serial_trader_training_batches_defaults_repeat_window_to_80_when_repeat_meta_missing_window(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []
    market_env_judge = object()

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: market_env_judge)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "merge_best_repeat_candidate_reports",
        lambda **kwargs: dict(kwargs.get("candidate_reports") or {}),
    )
    monkeypatch.setattr(helpers, "_build_repeat_result_entry", lambda **kwargs: {"result": "ok", **kwargs})
    monkeypatch.setattr(helpers, "_summarize_training_repeat_results", lambda **kwargs: {"summary": "ok", **kwargs})

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                }
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    assert len(call_log) == 1
    assert call_log[0]["window_days"] == 80
    assert call_log[0]["market_env_judge"] is market_env_judge


def test_run_serial_trader_training_batches_uses_best_repeat_as_canonical_result(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    run_ids = ["rl_stable_repeat_1", "rl_stable_repeat_2"]

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        run_id = run_ids.pop(0)
        return {
            "success": True,
            "run_id": run_id,
            "trader_type": "stable",
            "artifact_id": f"artifact_for_{run_id}",
            "manifest_path": f"runtime_data/training_runs/{run_id}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "artifact_id": f"artifact_for_{(kwargs.get('result') or {}).get('run_id') or ''}",
            "manifest_path": str((kwargs.get("result") or {}).get("manifest_path") or ""),
            "selection_artifact_path": "runtime_data/selection/reused_pool.json",
            "selection_reuse_run_id": str((kwargs.get("result") or {}).get("run_id") or ""),
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
        },
    )
    monkeypatch.setattr(
        helpers,
        "_build_repeat_result_entry",
        lambda **kwargs: {
            "repeat_index": int((kwargs.get("repeat_item") or {}).get("repeat_index") or 0),
            "repeat_selection_mode": str((kwargs.get("repeat_item") or {}).get("repeat_selection_mode") or ""),
            "result": dict(kwargs.get("result") or {}),
        },
    )
    monkeypatch.setattr(
        helpers,
        "_summarize_training_repeat_results",
        lambda **kwargs: {
            "best_repeat_run_id": "rl_stable_repeat_2",
            "repeat_runs_planned": len(kwargs.get("repeat_plan") or []),
            "repeat_runs_completed": len(kwargs.get("repeat_results") or []),
        },
    )

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    result = _as_str_object_dict(node.get("result"))
    assert str(result.get("run_id") or "") == "rl_stable_repeat_2"
    assert len(call_log) == 2
    second_meta = _as_str_object_dict(call_log[1].get("extra_metadata"))
    assert second_meta["selection_artifact_path"] == "runtime_data/selection/reused_pool.json"
    assert second_meta["selection_reuse_run_id"] == "rl_stable_repeat_1"
    assert "force_continue_artifact_id" not in second_meta
    assert "force_continue_manifest_path" not in second_meta
    assert "force_continue_source" not in second_meta


def test_run_serial_trader_training_batches_skips_same_pool_repeat_without_verified_selection_source(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "trader_type": "stable",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "metrics": {
                "compare": {
                    "challenger_summary": {
                        "quality_gate_passed": False,
                        "evidence_gate_passed": True,
                    }
                }
            },
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(helpers, "build_repeat_selection_reuse_overrides_from_candidate_reports", lambda **kwargs: {})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {
            "trader_type": "stable",
            "run_id": "rl_stable_repeat_1",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "quality_gate_passed": False,
            "evidence_gate_passed": True,
        },
    )
    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {"repeat_index": 1},
                },
                {
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {"repeat_index": 2},
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    results_by_trader_type = _as_str_object_dict(results.get("results_by_trader_type"))
    node = _as_str_object_dict(results_by_trader_type.get("stable"))
    repeat_results = node.get("repeat_results")
    repeat_summary = _as_str_object_dict(node.get("repeat_summary"))

    assert len(call_log) == 1
    assert node.get("status") == "done"
    assert isinstance(repeat_results, list)
    assert len(repeat_results) == 2
    skipped = _as_str_object_dict(repeat_results[1])
    skipped_result = _as_str_object_dict(skipped.get("result"))
    assert skipped.get("status") == "skipped"
    assert skipped.get("skip_reason") == "same_pool_reuse_source_missing"
    assert skipped_result.get("status") == "skipped"
    assert repeat_summary.get("repeat_runs_planned") == 2
    assert repeat_summary.get("repeat_runs_completed") == 2


def test_run_serial_trader_training_batches_skips_confirmation_seed_when_primary_paired_compare_fails(
    monkeypatch,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        return {
            "success": True,
            "run_id": "rl_stable_repeat_1",
            "trader_type": "stable",
            "artifact_id": "artifact_for_rl_stable_repeat_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_repeat_1/manifest.json",
            "promotion_decision": {
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "incumbent",
                },
            },
        }

    monkeypatch.setattr(helpers, "run_scheduled_trader_rl_training_job", _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(helpers, "resolve_formal_market_env_judge", lambda: object())
    monkeypatch.setattr(helpers, "build_repeat_search_signature", lambda **kwargs: {"ok": True, **kwargs})
    monkeypatch.setattr(
        helpers,
        "build_repeat_candidate_report_from_training_result",
        lambda **kwargs: {"selection_artifact_path": "runtime_data/selection/reused_pool.json"},
    )

    results = {"results_by_trader_type": {"stable": {"status": "planned"}}}
    trader_plan_contexts = {
        "stable": {
            "planned": {"trader_type": "stable"},
            "repeat_plan": [
                {
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "seed": 42,
                    "repeat_selection_mode": "new_pool",
                    "extra_metadata": {
                        "repeat_index": 1,
                        "schedule_mode": "formal",
                        "formal_repeat_confirmation_required": True,
                    },
                },
                {
                    "repeat_index": 2,
                    "repeat_total": 2,
                    "seed": 43,
                    "repeat_selection_mode": "same_pool",
                    "extra_metadata": {
                        "repeat_index": 2,
                        "schedule_mode": "formal",
                        "formal_repeat_confirmation_required": True,
                    },
                },
            ],
        }
    }

    helpers._run_serial_trader_training_batches(
        traders=["stable"],
        trader_plan_contexts=trader_plan_contexts,
        args=Namespace(dry_run=False),
        results=results,
        write_results=lambda: None,
        publish_active_training_task_update=None,
    )

    node = _as_str_object_dict(_as_str_object_dict(results.get("results_by_trader_type")).get("stable"))
    repeat_results = node.get("repeat_results")
    assert len(call_log) == 1
    assert isinstance(repeat_results, list)
    skipped = _as_str_object_dict(repeat_results[1])
    assert skipped.get("status") == "skipped"
    assert skipped.get("skip_reason") == "primary_paired_policy_raw_compare_not_passed"


@pytest.mark.parametrize("date_semantics, execution_change", [
    (RL_SERVING_DATE_SEMANTICS, "same"), (None, "same"), ("first_window_v0", "same"),
    ("as_of_aligned_latest_window_v1", "same"),
    *[(RL_SERVING_DATE_SEMANTICS, change) for change in ("missing", "unstamped", "bad_hash", "short_rows", "incomplete", "missing_version", "missing_semantics", "resigned_fee")],
])
def test_primary_formal_repeat_requires_policy_raw_challenger_winner_and_account_contract(date_semantics, execution_change, tmp_path: Path) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    result = {
        "success": True,
        "promotion_decision": {
            "policy_raw_compare": {
                "status": "ready",
                "winner": "challenger",
                "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
                "shared_execution_condition_identity": _shared_execution_identity(),
                "bound_market_env": _bound_market_env_identity(),
                "sector_calibration": _sector_calibration_identity(),
                "promotion_metric_scope": "post_training_oos",
                "incumbent_artifact_id": "incumbent-artifact",
                "compare_window_start": "2026-07-13",
                "compare_window_end": "2026-08-14",
                "evaluation_snapshot_input_receipt": _snapshot_input_receipt(start="2026-07-10", end="2026-08-14"),
                "account_seed_content_digest": "account-seed-v1",
                "selector_snapshot_content_digest": "selector-snapshot-v1",
                "account_seed_contract_version": (
                    POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                ),
                "rolling_research_account_evidence": {
                    "status": "ok",
                    "semantics_version": "account_epoch_events_continuous_t1_v1",
                    "effective_execution_day_count": 25,
                    "continuity_contract_digest": "continuous-account-contract",
                },
            },
        },
    }

    _bind_temporal_result_fixture(result, tmp_path, cutoff="2026-07-10")
    if date_semantics is None:
        result["promotion_decision"]["policy_raw_compare"].pop("rl_serving_date_semantics")
    else:
        result["promotion_decision"]["policy_raw_compare"]["rl_serving_date_semantics"] = date_semantics
    if date_semantics != RL_SERVING_DATE_SEMANTICS:
        assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
        return
    compare = result["promotion_decision"]["policy_raw_compare"]
    shared = compare["shared_execution_condition_identity"]
    if execution_change == "missing":
        compare.pop("shared_execution_condition_identity")
    elif execution_change == "unstamped":
        shared.pop("content_digest")
    elif execution_change == "bad_hash":
        shared["content_digest"] = "0" * 64
    elif execution_change == "short_rows":
        shared["transition_market_identities"] = shared["transition_market_identities"][:-1]
    elif execution_change == "incomplete":
        shared["status"] = "incomplete"
    elif execution_change == "missing_version":
        shared.pop("identity_version")
    elif execution_change == "missing_semantics":
        shared.pop("execution_semantics")
    elif execution_change == "resigned_fee":
        shared["commission"] = 0.0005
        body = {key: value for key, value in shared.items() if key not in {"status", "reasons", "content_digest", "facts_only"}}
        shared["content_digest"] = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
    from zservices.training.rl_training_runtime_schedule import extract_policy_raw_consensus_identity

    identity = extract_policy_raw_consensus_identity(compare)
    if execution_change not in {"same", "resigned_fee"}:
        assert identity["shared_execution_condition_content_digest"] == ""
        assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
        return
    assert identity["shared_execution_condition_content_digest"] == shared["content_digest"]
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is True
    for field in (
        "incumbent_artifact_id",
        "compare_window_start",
        "compare_window_end",
        "account_seed_content_digest",
        "selector_snapshot_content_digest",
    ):
        missing_identity = json.loads(json.dumps(result))
        missing_identity["promotion_decision"]["policy_raw_compare"][field] = ""
        assert (
            helpers._primary_policy_raw_repeat_preliminary_passed(
                result=missing_identity
            )
            is False
        )
    result["promotion_decision"]["policy_raw_compare"].pop(
        "rolling_research_account_evidence"
    )
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
    result["promotion_decision"]["policy_raw_compare"][
        "rolling_research_account_evidence"
    ] = {
        "status": "ok",
        "semantics_version": "account_epoch_events_continuous_t1_v1",
        "effective_execution_day_count": 25,
        "continuity_contract_digest": "continuous-account-contract",
    }
    result["promotion_decision"]["policy_raw_compare"]["account_seed_contract_version"] = ""
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False
    result["promotion_decision"]["policy_raw_compare"][
        "account_seed_contract_version"
    ] = POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
    result["promotion_decision"]["policy_raw_compare"]["winner"] = "incumbent"
    assert helpers._primary_policy_raw_repeat_preliminary_passed(result=result) is False


def test_resolve_batch_input_context_merges_schedule_compare_baseline_map(monkeypatch) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["compare_baseline_map"] = dict(kwargs.get("compare_baseline_map") or {})
        return {"status": "ready"}, None

    monkeypatch.setattr(helpers, "_latest_snapshot_trade_date_ymd_from_receipts", lambda **kwargs: "")
    monkeypatch.setattr(helpers, "_ymd_to_iso", lambda ymd: None)
    monkeypatch.setattr(helpers, "_parse_reuse_selection_mapping", lambda raw, traders: {})
    monkeypatch.setattr(helpers, "_parse_run_id_mapping", lambda raw, traders, arg_name: {})
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date="2026-06-26"),
        sched={
            "trend": {
                "compare_baseline_run_id": "rl_trend_20260630_143434_44086",
            }
        },
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_schedule_baseline",
    )

    assert out["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}
    assert captured["compare_baseline_map"] == {"trend": "rl_trend_20260630_143434_44086"}


@pytest.mark.parametrize(
    ("receipt_status", "expected_date", "expected_source"),
    [
        ("ready_after_refresh", "2026-07-01", "unified_snapshot_receipt"),
        ("stale_after_refresh", "2026-07-02", "stock_selection_history"),
        (None, "2026-07-02", "stock_selection_history"),
    ],
)
def test_resolve_batch_input_context_reads_snapshot_receipt_and_selection_history(
    monkeypatch,
    tmp_path: Path,
    _provide_authoritative_training_date_for_batch_tests: Callable[..., str | None],
    receipt_status: str | None,
    expected_date: str,
    expected_source: str,
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    snapshot_root = tmp_path / "runtime_data" / "stock_selection_history"
    snapshot_root.mkdir(parents=True, exist_ok=True)
    (snapshot_root / "2026-07-01_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    (snapshot_root / "2026-07-02_stock_selection_by_trader.json").write_text("{}\n", encoding="utf-8")
    if receipt_status is not None:
        receipts = tmp_path / "runtime_data" / "tmp" / "run_receipts"
        receipts.mkdir(parents=True)
        receipt_path = receipts / "20260702T010000Z__trad_data_unified_snapshot_refresh__x__finish__fixture.json"
        receipt_path.write_text(json.dumps({"payload": {
            "status": receipt_status,
            "latest_stock_daily_ymd": "20260701",
            "refresh_reason": "scheduled_refresh",
        }}), encoding="utf-8")
        original_receipt = receipt_path.read_bytes()
    captured: dict[str, object] = {}

    def _fake_build_training_preflight_or_blocked(**kwargs):
        captured["as_of_date"] = str(kwargs.get("as_of_date") or "")
        return {"status": "ready"}, None

    monkeypatch.setattr(
        helpers, "_latest_snapshot_trade_date_ymd_from_receipts",
        _provide_authoritative_training_date_for_batch_tests,
    )
    monkeypatch.setattr(helpers, "_build_training_preflight_or_blocked", _fake_build_training_preflight_or_blocked)

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date=""),
        sched={"trend": {}},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_stock_selection_date",
    )

    assert out["as_of_date"] == expected_date
    assert out["auto_stock_selection_as_of_date"] == "2026-07-02"
    assert out["as_of_date_source"] == expected_source
    assert captured["as_of_date"] == expected_date
    if receipt_status is not None:
        assert receipt_path.read_bytes() == original_receipt


def test_resolve_batch_input_context_blocks_without_authoritative_date(
    monkeypatch,
    tmp_path: Path,
    _provide_authoritative_training_date_for_batch_tests: Callable[..., str | None],
) -> None:
    from tools import rl_training_schedule_batch_helpers as helpers

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        helpers, "_latest_snapshot_trade_date_ymd_from_receipts",
        _provide_authoritative_training_date_for_batch_tests,
    )

    out = helpers._resolve_batch_input_context(
        args=_build_args(as_of_date=""),
        sched={"trend": {}},
        sched_path=Path("config/training_schedule.json"),
        traders=["trend"],
        batch_id="batch_ctx_missing_date",
    )

    assert out["as_of_date"] == ""
    assert out["as_of_date_source"] == "unavailable"
    assert out["training_preflight"]["status"] == "blocked"
    assert out["blocked_preflight_payload"]["reason"] == "training_as_of_date_unresolved"


def test_latest_snapshot_trade_date_requires_a_published_non_test_snapshot(tmp_path) -> None:
    receipts_dir = tmp_path / "runtime_data" / "tmp" / "run_receipts"
    receipts_dir.mkdir(parents=True)
    actual_receipt = receipts_dir / "20260710T010000Z__trad_data_unified_snapshot_refresh__x__finish__actual.json"
    actual_receipt.write_text(
        json.dumps(
            {
                "payload": {
                    "status": "ready_after_refresh",
                    "latest_stock_daily_ymd": "20260710",
                    "refresh_reason": "scheduled_refresh",
                },
            }
        ),
        encoding="utf-8",
    )
    test_receipt = receipts_dir / "20260712T010000Z__trad_data_unified_snapshot_refresh__x__finish__test.json"
    test_receipt.write_text(
        json.dumps(
            {
                "payload": {
                    "status": "ready_after_refresh",
                    "latest_stock_daily_ymd": "20260323",
                    "refresh_reason": "unit_test_refresh",
                    "source": "/tmp/pytest-of-root/test_snapshot",
                }
            }
        ),
        encoding="utf-8",
    )

    stale_receipt = receipts_dir / "20260713T010000Z__trad_data_unified_snapshot_refresh__x__finish__stale.json"
    stale_receipt.write_text(
        json.dumps(
            {
                "status": "success",
                "payload": {
                    "status": "stale_after_refresh",
                    "latest_stock_daily_ymd": "20260713",
                    "refresh_reason": "scheduled_refresh",
                },
            }
        ),
        encoding="utf-8",
    )
    assert _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir) == "20260710"
    actual_receipt.unlink()
    assert _latest_snapshot_trade_date_ymd_from_receipts(receipts_dir=receipts_dir) is None


def test_main_serial_parent_publishes_repeat_level_active_task_updates(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    _write_test_incumbent_registry(tmp_path, ["stable"])

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )

    from zservices.sector.sector_feature_provider import resolve_rl_sector_calibration_binding

    calibration_file = Path("runtime_data/sector_env_model_last.json")
    calibration_file.parent.mkdir(parents=True, exist_ok=True)
    calibration_file.write_text('{"calibration":{"heat_strength_high":0.23,"heat_strength_low":-0.19}}', encoding="utf-8")
    thresholds: list[float] = []
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        thresholds.append(resolve_rl_sector_calibration_binding({})["heat_strength_high"])
        calibration_file.write_text('{"calibration":{"heat_strength_high":0.31,"heat_strength_low":-0.29}}', encoding="utf-8")
        call_log.append(dict(kwargs))
        trader_type = str(kwargs["trader_type"])
        repeat_index = int((kwargs.get("extra_metadata") or {}).get("repeat_index") or len(call_log))
        result = {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {
                "decision": "keep_incumbent",
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "incumbent_artifact_id": "incumbent-artifact",
                    "compare_window_start": "2026-03-23",
                    "compare_window_end": "2026-04-24",
                    "evaluation_snapshot_input_receipt": _snapshot_input_receipt(start="2026-03-20", end="2026-04-24"),
                    "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
                    "shared_execution_condition_identity": _shared_execution_identity(),
                    "bound_market_env": _bound_market_env_identity(trader_type),
                    "sector_calibration": _sector_calibration_identity(trader_type),
                    "account_seed_content_digest": "account-seed-v1",
                    "selector_snapshot_content_digest": "selector-snapshot-v1",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }

        _bind_temporal_result_fixture(result, tmp_path / f"temporal_repeat_{repeat_index}", cutoff="2026-03-22")
        return result

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    assert thresholds == [0.23, 0.23]
    assert resolve_rl_sector_calibration_binding({})["heat_strength_high"] == 0.31
    capsys.readouterr()

    events = [_as_str_object_dict(item.get("payload")) for item in upserts]
    event_names = [str(item.get("last_event") or "") for item in events]
    assert event_names == [
        "batch_started",
        "trader_started",
        "repeat_started",
        "repeat_completed",
        "repeat_started",
        "repeat_completed",
        "trader_completed",
    ]
    first_repeat_started = events[2]
    assert first_repeat_started["active_traders"] == ["stable"]
    first_repeat_detail = _as_str_object_dict(first_repeat_started.get("last_event_detail"))
    assert first_repeat_detail["repeat_index"] == 1
    assert first_repeat_detail["repeat_total"] == 2
    assert first_repeat_detail["completed_repeats"] == 0
    assert first_repeat_detail["remaining_repeats"] == 1
    second_repeat_completed = events[5]
    second_repeat_completed_detail = _as_str_object_dict(second_repeat_completed.get("last_event_detail"))
    assert second_repeat_completed_detail["repeat_index"] == 2
    assert second_repeat_completed_detail["completed_repeats"] == 2
    assert second_repeat_completed_detail["remaining_repeats"] == 0
    trader_completed_payload = events[6]
    assert trader_completed_payload["completed_units"] == 1
    assert trader_completed_payload["active_traders"] == []
    assert len(removes) == 1


def test_main_current_formal_baseline_align_repeat_stays_same_pool_but_does_not_continue_model(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":2,"repeat_seed_stride":1,'
            '"formal_repeat_selection_mode":"same_pool","stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    baseline_manifest = (
        tmp_path
        / "runtime_data"
        / "training_runs"
        / "rl_explorer_20260620_085646_8276"
        / "manifest.json"
    )
    baseline_manifest.parent.mkdir(parents=True, exist_ok=True)
    baseline_manifest.write_text(
        json.dumps(
            {
                "run_id": "rl_explorer_20260620_085646_8276",
                "as_of_date": "2026-06-20",
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    (tmp_path / "runtime_data" / "trader_rl_incumbent_registry.json").write_text(
        json.dumps(
            {
                "incumbents": {
                    "explorer": {
                        "artifact_id": "incumbent-artifact",
                        "manifest_path": f"/app/{baseline_manifest.relative_to(tmp_path).as_posix()}",
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "upsert_active_training_task", lambda **kwargs: dict(kwargs.get("payload") or {}))
    monkeypatch.setattr(mod, "remove_active_training_task", lambda **kwargs: None)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 3,
            "oldest_trade_date": "20260320",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "ensure_pit_market_env_daily_facts_ready",
        lambda **kwargs: {"ready": True, "status": "ready", "effective_source": "cache_hit"},
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "ready",
            "requested_symbols": 240,
            "loaded_symbols": 235,
            "missing_symbols": 5,
            "wall_seconds": 4.5,
            "per_trader": {},
        },
    )
    call_log: list[dict[str, object]] = []

    def _fake_run_scheduled_trader_rl_training_job(**kwargs):
        call_log.append(dict(kwargs))
        repeat_meta = _as_str_object_dict(kwargs.get("extra_metadata"))
        repeat_index = int(repeat_meta.get("repeat_index") or len(call_log))
        trader_type = str(kwargs["trader_type"])
        result = {
            "success": True,
            "run_id": f"rl_{trader_type}_repeat_{repeat_index}",
            "artifact_id": f"artifact_{repeat_index}",
            "manifest_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/manifest.json",
            "selection_artifact_path": f"runtime_data/training_runs/rl_{trader_type}_repeat_{repeat_index}/selection_symbols.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {
                "decision": "keep_incumbent",
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {
                    "status": "ready",
                    "winner": "challenger",
                    "promotion_metric_scope": "post_training_oos",
                    "incumbent_artifact_id": "incumbent-artifact",
                    "compare_window_start": "2026-06-22",
                    "compare_window_end": "2026-07-24",
                    "evaluation_snapshot_input_receipt": _snapshot_input_receipt(start="2026-06-19", end="2026-07-24"),
                    "rl_serving_date_semantics": RL_SERVING_DATE_SEMANTICS,
                    "shared_execution_condition_identity": _shared_execution_identity(),
                    "bound_market_env": _bound_market_env_identity(trader_type),
                    "sector_calibration": _sector_calibration_identity(trader_type),
                    "account_seed_content_digest": "account-seed-v1",
                    "selector_snapshot_content_digest": "selector-snapshot-v1",
                    "account_seed_contract_version": (
                        POLICY_RAW_EQUAL_SEAT_ACCOUNT_CONTRACT_VERSION
                    ),
                    "rolling_research_account_evidence": {
                        "status": "ok",
                        "semantics_version": "account_epoch_events_continuous_t1_v1",
                        "effective_execution_day_count": 25,
                        "continuity_contract_digest": "continuous-account-contract",
                    },
                },
            },
        }

        _bind_temporal_result_fixture(result, tmp_path / f"temporal_repeat_{repeat_index}", cutoff="2026-06-20")
        return result

    _patch_scheduled_training_job(monkeypatch, mod, _fake_run_scheduled_trader_rl_training_job)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
            "--as-of-date",
            "2026-06-20",
            "--reuse-selection-from-run-id",
            "rl_explorer_20260620_085646_8276",
            "--compare-baseline-run-id",
            "rl_explorer_20260620_085646_8276",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert len(call_log) == 2
    first_meta = _as_str_object_dict(call_log[0].get("extra_metadata"))
    second_meta = _as_str_object_dict(call_log[1].get("extra_metadata"))
    assert bool(first_meta.get("disable_incumbent_continue")) is True
    assert bool(second_meta.get("disable_incumbent_continue")) is True
    assert str(first_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert str(second_meta.get("selection_reuse_run_id") or "") == "rl_explorer_20260620_085646_8276"
    assert "force_continue_artifact_id" not in second_meta
    assert "force_continue_manifest_path" not in second_meta
    assert "force_continue_source" not in second_meta


def test_main_inner_child_run_does_not_publish_active_task(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    monkeypatch.setattr(
        mod,
        "upsert_active_training_task",
        _fake_upsert_active_training_task,
    )
    monkeypatch.setattr(
        mod,
        "remove_active_training_task",
        _fake_remove_active_training_task,
    )
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_1",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_1/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    assert upserts == []
    assert removes == []


def test_main_inner_child_run_writes_finished_at_utc(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "finished"
    assert isinstance(payload.get("finished_at_utc"), str)
    assert payload["finished_at_utc"].endswith("Z")


def test_main_marks_started_batch_interrupted_and_clears_active_task(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    def _raise_interrupt(**_kwargs: object) -> object:
        raise KeyboardInterrupt("test_interrupt")

    monkeypatch.setattr(mod, "upsert_active_training_task", _fake_upsert_active_training_task)
    monkeypatch.setattr(mod, "remove_active_training_task", _fake_remove_active_training_task)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    _patch_scheduled_training_job(monkeypatch, mod, _raise_interrupt)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 130
    assert '"status": "interrupted"' in capsys.readouterr().out

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "interrupted"
    assert payload["reason"] == "interrupted_by_signal_or_keyboard_interrupt"
    assert payload["interruption"] == {"message": "test_interrupt"}
    assert len(removes) == 1
    event_payloads = [_as_str_object_dict(item.get("payload")) for item in upserts]
    assert event_payloads[-1]["status"] == "interrupted"


def test_main_marks_started_batch_failed_on_runtime_error_and_clears_active_task(
    monkeypatch,
    tmp_path,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    upserts: list[dict[str, object]] = []
    removes: list[dict[str, object]] = []

    def _fake_upsert_active_training_task(**kwargs: object) -> dict[str, object]:
        item = _as_str_object_dict(kwargs)
        upserts.append(item)
        return _as_str_object_dict(item.get("payload"))

    def _fake_remove_active_training_task(**kwargs: object) -> None:
        removes.append(_as_str_object_dict(kwargs))

    def _raise_runtime_error(**_kwargs: object) -> object:
        raise RuntimeError("formal_candidate_snapshot_selector_version_required")

    monkeypatch.setattr(mod, "upsert_active_training_task", _fake_upsert_active_training_task)
    monkeypatch.setattr(mod, "remove_active_training_task", _fake_remove_active_training_task)
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(mod, "_acquire_outer_trader_locks", lambda **kwargs: ([], {}, None))
    _patch_scheduled_training_job(monkeypatch, mod, _raise_runtime_error)
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
        ],
    )

    with pytest.raises(RuntimeError, match="formal_candidate_snapshot_selector_version_required"):
        mod.main()

    batch_files = sorted((tmp_path / "runtime_data" / "tmp" / "rl_training_batch").glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    assert payload["status"] == "failed"
    assert payload["reason"] == "formal_candidate_snapshot_selector_version_required"
    assert isinstance(payload.get("finished_at_utc"), str)
    assert payload["finished_at_utc"].endswith("Z")
    assert len(removes) == 1
    event_payloads = [_as_str_object_dict(item.get("payload")) for item in upserts]
    assert event_payloads[-1]["status"] == "failed"

    last_payload = json.loads(
        (tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json").read_text(encoding="utf-8")
    )
    assert last_payload["status"] == "failed"
    assert last_payload["reason"] == "formal_candidate_snapshot_selector_version_required"


def test_main_inner_child_run_does_not_overwrite_batch_last(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text('{"batch_id":"outer_parent","status":"running"}\n', encoding="utf-8")

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    last_payload = json.loads(last_path.read_text(encoding="utf-8"))
    assert last_payload["batch_id"] == "outer_parent"
    assert last_payload["status"] == "running"


def test_main_diagnostic_schedule_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool_paired_control"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_diag_finished",
            "manifest_path": "runtime_data/training_runs/rl_stable_diag_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "research" / "rl_training_batches"
    batch_files = sorted(batch_dir.glob("*/batch/*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_formal_evidence_batch_does_not_overwrite_last_pointers(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"request_source":"goal_current_formal_baseline_align",'
            '"request_purpose":"explorer_same_day_current_formal_baseline_evidence"}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_formal_evidence_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_formal_evidence_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_manual_compat_child_batch_without_request_purpose_does_not_overwrite_last_pointers(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"explorer":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500},'
            '"__manual_compat_training__":{"enabled":true,"selected_traders":["explorer"],'
            '"formal_repeat_runs":1,"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"eval_episodes":5,"base_seed":42,"pass_index":1,"pass_seed":42,'
            '"pass_seed_stride":1000,"disable_shadow_reset":true,"disable_incumbent_continue":true}}\n'
        ),
        encoding="utf-8",
    )
    batch_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    batch_last_path.parent.mkdir(parents=True, exist_ok=True)
    batch_last_path.write_text('{"batch_id":"outer_parent","status":"finished"}\n', encoding="utf-8")
    homogeneity_last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity_last.json"
    homogeneity_last_path.write_text('{"batch_id":"outer_parent","report_kind":"parent"}\n', encoding="utf-8")

    receipts: list[dict[str, object]] = []
    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: receipts.append(dict(kwargs)))
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_explorer_manual_compat_child_finished",
            "manifest_path": "runtime_data/training_runs/rl_explorer_manual_compat_child_finished/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "explorer",
            "--max-parallel-traders",
            "1",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    assert json.loads(batch_files[0].read_text(encoding="utf-8"))["batch_id"] != "outer_parent"
    batch_last_payload = json.loads(batch_last_path.read_text(encoding="utf-8"))
    assert batch_last_payload["batch_id"] == "outer_parent"
    assert batch_last_payload["status"] == "finished"
    homogeneity_last_payload = json.loads(homogeneity_last_path.read_text(encoding="utf-8"))
    assert homogeneity_last_payload["batch_id"] == "outer_parent"
    assert homogeneity_last_payload["report_kind"] == "parent"
    finish_receipt = next(
        item for item in receipts if item.get("kind") == "rl_training_batch" and item.get("stage") == "finish"
    )
    finish_payload = _as_str_object_dict(finish_receipt.get("payload"))
    assert finish_payload["published_last"] is False
    assert finish_payload["last_path"] == ""
    assert finish_payload["homogeneity_report_last_path"] == ""


def test_main_inner_child_run_records_training_preflight(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"market_env_index_symbol":"399006.SZ",'
            '"market_env_lookback_days":160}}\n'
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(mod, "best_effort_write_run_receipt", lambda **kwargs: None)
    monkeypatch.setattr(
        mod,
        "_collect_local_index_daily_coverage",
        lambda **kwargs: {
            "dataset_dir": "trad_data/unified/raw/index/daily",
            "exists": True,
            "snapshot_file_count": 4,
            "oldest_trade_date": "20260318",
            "latest_trade_date": "20260322",
        },
    )
    monkeypatch.setattr(
        mod,
        "_prewarm_ohlcv_cache_for_batch",
        lambda **kwargs: {
            "status": "skipped",
            "reason": "inner_child_run",
            "requested_symbols": 0,
            "loaded_symbols": 0,
            "missing_symbols": 0,
            "wall_seconds": 0.0,
            "per_trader": {},
        },
    )
    _patch_scheduled_training_job(
        monkeypatch,
        mod,
        lambda **kwargs: {
            "success": True,
            "run_id": "rl_stable_test_preflight",
            "manifest_path": "runtime_data/training_runs/rl_stable_test_preflight/manifest.json",
            "metrics": {"eval": {}, "compare": {"challenger_summary": {"quality_gate_passed": True}}},
            "evidence_gate": {"passed": True},
            "promotion_decision": {"decision": "keep_incumbent"},
        },
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
            "--max-parallel-traders",
            "1",
            "--inner-child-run",
            "--as-of-date",
            "2026-03-22",
        ],
    )

    assert mod.main() == 0
    capsys.readouterr()

    batch_dir = tmp_path / "runtime_data" / "tmp" / "rl_training_batch"
    batch_files = sorted(batch_dir.glob("*.json"))
    assert len(batch_files) == 1
    payload = json.loads(batch_files[0].read_text(encoding="utf-8"))
    training_preflight = dict(payload.get("training_preflight") or {})
    assert training_preflight["facts_only"] is True
    assert training_preflight["index_daily"]["status"] == "ready"
    assert training_preflight["market_env_daily_facts"]["status"] == "skipped"
    assert training_preflight["market_env_cache_targets"]["index_symbols"] == ["399006.SZ"]
    assert training_preflight["market_env_cache_targets"]["lookback_days"] == 160
    assert training_preflight["plan_input_consistency"]["status"] == "skipped"
    assert training_preflight["plan_input_consistency"]["refresh_status"] == "skipped_inner_child_run"
    assert training_preflight["stock_selection_quality_quickcheck"]["status"] == "skipped"
    assert training_preflight["ohlcv_prewarm"]["status"] == "skipped"
    summary = dict(training_preflight.get("summary") or {})
    assert summary["market_env_ready"] is False
    assert summary["market_env_effective_source"] == "inner_child_run"
    assert summary["plan_input_consistency_status"] == "skipped"
    assert summary["plan_input_consistency_refresh_status"] == "skipped_inner_child_run"
    assert summary["selector_quality_quickcheck_status"] == "skipped"
    assert summary["selector_quality_quickcheck_severe_trader_count"] == 0
    assert summary["ohlcv_prewarm_status"] == "skipped"


def test_main_blocks_tmp_diagnostic_schedule_without_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "diagnostic_schedule_requires_allow_flag" in out


def test_main_allows_tmp_diagnostic_schedule_with_allow_flag(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_regular_schedule_when_shadow_reset_enabled(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "trend",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "shadow_reset_requires_explicit_diagnostic_tool" in out


def test_main_allows_shadow_reset_only_for_explicit_diagnostic_schedule(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "shadow_diag.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"shadow_reset_diagnostic",'
            '"shadow_reset_diagnostic_allowed":true},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,"shadow_reset_enabled":true}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/shadow_diag.json",
            "--trader-types",
            "trend",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_dry_run_does_not_write_batch_homogeneity_or_receipt_artifacts(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "diag_schedule.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"diagnostic_kind":"same_pool"},'
            '"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/diag_schedule.json",
            "--trader-types",
            "stable",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out
    payload = json.loads(out)
    assert payload["dry_run"] is True
    assert payload["execution_status"] == "not_started"
    assert isinstance(payload["training_preflight_summary"], dict)
    assert "不能据此判断正式训练或晋级就绪" in payload["interpretation"]
    assert payload["result_path"] == ""
    assert payload["planned_result_path"].endswith(
        "rl_training_batches/" + payload["batch_id"] + "/batch/" + payload["batch_id"] + ".json"
    )
    assert not (tmp_path / "runtime_data" / "research" / "rl_training_batches").exists()
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_batch").exists()
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_training_homogeneity").exists()
    assert not (tmp_path / "runtime_data" / "tmp" / "locks").exists()
    receipts = tmp_path / "runtime_data" / "run_receipts"
    assert not receipts.exists()


@pytest.mark.parametrize("dry_run", [True, False])
def test_outer_training_lock_preserves_owner_and_allows_read_only_preflight(
    monkeypatch, tmp_path, dry_run: bool,
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    owner_locks, owner_paths, busy = mod._acquire_trader_locks(traders=["stable"])
    assert busy is None
    assert len(owner_locks) == 1
    try:
        locks, paths, busy = mod._acquire_outer_trader_locks(
            args=Namespace(inner_child_run=False, dry_run=dry_run), traders=["stable"],
        )
        assert locks == []
        assert paths == ({} if dry_run else owner_paths)
        assert busy == (None if dry_run else "stable")
        assert mod.try_acquire_process_lock(path=owner_paths["stable"]) is None
    finally:
        for lock in owner_locks:
            lock.release()
    locks, _, busy = mod._acquire_outer_trader_locks(
        args=Namespace(inner_child_run=False, dry_run=False), traders=["stable"],
    )
    try:
        assert busy is None
        assert len(locks) == 1
    finally:
        for lock in locks:
            lock.release()


def test_regression_dry_run_does_not_create_regression_artifacts(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    calls: list[tuple[str, str]] = []

    def _fake_run_one_batch(*, mode: str, bid: str) -> dict[str, object]:
        calls.append((mode, bid))
        return {"dry_run": True, "batch_id": bid}

    args = Namespace(dry_run=True)
    assert (
        mod._run_regression_mode(
            args=args,
            traders=["trend"],
            as_of_date="2026-09-18",
            run_one_batch=_fake_run_one_batch,
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload["dry_run"] is True
    assert [mode for mode, _ in calls] == ["smoke", "formal"]
    assert not (tmp_path / "runtime_data" / "tmp" / "rl_reward_regression").exists()


def test_main_allows_nonformal_observation_only_for_research_diagnostic_schedule(
    monkeypatch, tmp_path, capsys
) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "runtime_data" / "tmp"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "observation_candidate.json").write_text(
        (
            '{"__schedule_meta__":{"diagnostic_only":true,"research_only":true},'
            '"trend":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v11_global_market_env_candidate"}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "runtime_data/tmp/observation_candidate.json",
            "--trader-types",
            "trend",
            "--allow-diagnostic-schedule",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out


def test_main_blocks_schedule_when_formal_observation_schema_mismatches(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"stable":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v9_sector13"}}\n'
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "stable",
        ],
    )

    assert mod.main() == 2
    out = capsys.readouterr().out
    assert "formal_observation_schema_mismatch" in out
    assert "stable=d1_observation_v9_sector13" in out
    assert f"formal_compat_default={RL_OBSERVATION_SCHEMA_VERSION_FORMAL}" in out


def test_main_accepts_opportunistic_v11_as_trader_formal_schema(monkeypatch, tmp_path, capsys) -> None:
    from tools import run_rl_training_from_schedule as mod

    monkeypatch.chdir(tmp_path)
    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "training_schedule.json").write_text(
        (
            '{"opportunistic":{"window_days":365,"formal_repeat_runs":1,"repeat_seed_stride":1,'
            '"stage1_timesteps":1000,"stage2_timesteps":500,'
            '"observation_schema_version":"d1_observation_v11_global_market_env_candidate"}}\n'
        ),
        encoding="utf-8",
    )
    last_path = tmp_path / "runtime_data" / "tmp" / "rl_training_batch_last.json"
    last_path.parent.mkdir(parents=True, exist_ok=True)
    last_path.write_text('{"batch_id":"existing_formal","status":"finished"}\n', encoding="utf-8")
    monkeypatch.setattr(
        "sys.argv",
        [
            "run_rl_training_from_schedule.py",
            "--schedule-path",
            "config/training_schedule.json",
            "--trader-types",
            "opportunistic",
            "--dry-run",
        ],
    )

    assert mod.main() == 0
    out = capsys.readouterr().out
    assert '"status": "success"' in out
    assert json.loads(last_path.read_text(encoding="utf-8")) == {
        "batch_id": "existing_formal",
        "status": "finished",
    }
