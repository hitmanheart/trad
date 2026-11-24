import json
from copy import deepcopy
from pathlib import Path

import pytest

from zservices.training.rl_training_runtime_schedule import (
    _resolve_formal_temporal_oos_status,
    build_continue_overrides_from_candidate_reports,
    build_policy_raw_qualification_facts,
    build_relative_cross_seed_prior,
    build_repeat_candidate_report_from_training_result,
    build_repeat_search_reuse_diagnostics,
    build_repeat_search_signature,
    build_repeat_selection_reuse_overrides_from_candidate_reports,
    build_training_repeat_plan,
    extract_policy_raw_consensus_identity,
    merge_best_repeat_candidate_reports,
    primary_policy_raw_repeat_preliminary_passed,
    resolve_canonical_repeat_result,
    resolve_policy_raw_bound_market_env_digest,
    resolve_policy_raw_qualification_facts,
    resolve_policy_raw_sector_calibration_digest,
    resolve_training_repeat_selection_mode,
    summarize_training_repeat_results,
)


def test_policy_raw_qualification_is_produced_once_and_read_from_canonical_node() -> None:
    canonical = build_policy_raw_qualification_facts(
        challenger_fairness={
            "can_be_used_for_replace_decision": True,
            "temporal_oos_qualification": {
                "status": "ok",
                "challenger_training_as_of_date": "2026-07-24",
                "compare_window_start": "2026-07-27",
                "compare_window_end": "2026-08-28",
                "can_be_used_for_replace_decision": True,
            },
        },
        incumbent_fairness={"can_be_used_for_replace_decision": True},
        promotion_metric_scope="recent_fair25d",
        recent_fair25d_status="ok",
        recent_fair25d_reason="recent_fair25d_fresh_and_pre_registered",
    )
    compare = {
        "policy_raw_fairness_qualification": canonical,
        "compare_summary": {
            "policy_raw_execution_evidence": {
                "fairness_window_qualification": {
                    "status": "conflicting_legacy_copy",
                    "can_be_used_for_replace_decision": False,
                }
            }
        },
    }
    resolved = resolve_policy_raw_qualification_facts(compare)
    assert resolved["qualification_source"] == "policy_raw_compare"
    assert resolved["can_be_used_for_model_promotion"] is True
    assert resolved["temporal_oos_qualification"]["status"] == "ok"


@pytest.mark.parametrize("case", ["denied", "missing", "null", "empty", "list", "text", "bad_status", "nonbool"])
def test_current_qualification_is_fail_closed_without_legacy_fallback(case: str) -> None:
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare

    compare = _policy_raw_compare()
    canonical = _require_object(compare["policy_raw_fairness_qualification"])
    if case == "denied":
        canonical.update(status="unavailable", can_be_used_for_model_promotion=False,
                         can_be_used_for_replace_decision=False, reason="producer_denied")
    elif case == "missing":
        compare.pop("policy_raw_fairness_qualification")
    elif case == "null":
        compare["policy_raw_fairness_qualification"] = None
    elif case == "empty":
        compare["policy_raw_fairness_qualification"] = {}
    elif case == "list":
        compare["policy_raw_fairness_qualification"] = []
    elif case == "text":
        compare["policy_raw_fairness_qualification"] = "ok"
    elif case == "bad_status":
        canonical["status"] = {}
    elif case == "nonbool":
        canonical["can_be_used_for_model_promotion"] = "true"
    if case in {"denied", "bad_status", "nonbool"}:
        compare["policy_raw_fairness_qualification"] = canonical
    original = deepcopy(compare)
    for _ in range(2):
        result = resolve_policy_raw_qualification_facts(compare)
        assert result["can_be_used_for_model_promotion"] is False
        assert result["qualification_source"] == (
            "legacy_policy_raw_execution_evidence" if case == "missing" else "policy_raw_compare"
        )
        if case != "missing":
            assert _resolve_formal_temporal_oos_status(
                {}, training_as_of_date="2026-06-10", policy_raw_compare=compare,
                strict_recent_identity=True,
            ) == ""
    assert compare == original


def test_historical_qualification_remains_readable_but_cannot_start_current_seed2() -> None:
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare

    compare = _policy_raw_compare()
    compare.pop("policy_raw_fairness_qualification")
    result = resolve_policy_raw_qualification_facts(compare)
    assert result["legacy_read_only"] is True
    assert result["can_be_used_for_replace_decision"] is False
    assert result["can_be_used_for_model_promotion"] is False
    assert primary_policy_raw_repeat_preliminary_passed(
        result={"success": True, "promotion_decision": {"policy_raw_compare": compare}}
    ) is False


def _bound_market_env_identity() -> dict[str, object]:
    def lane(version: str, sha: str) -> dict[str, object]:
        return {"trend": {
            "model_version_id": version, "index_symbol": "000001.SH",
            "range_start": "2026-01-01", "range_end": "2026-07-16",
            "frame": {
                "contract_version": "pandas_hash_pandas_object_le_u64_active_basket_warmup_v2",
                "stage": "replay_bound_market_env", "sha256": sha * 64,
                "pandas_version": "2.3.0", "symbol_count": 1, "row_count": 100,
                "column_count_min": 9, "column_count_max": 9,
                "covers": ["symbol", "index", "columns", "dtype", "values"],
            },
        }}
    return {"challenger": lane("candidate-market-env", "a"), "incumbent": lane("incumbent-market-env", "b")}


def _sector_identity() -> dict[str, object]:
    return {lane: {"trend": {"binding_version": "legacy_runtime_snapshot", "heat_strength_high": high,
                            "heat_strength_low": -0.2}} for lane, high in (("challenger", 0.3), ("incumbent", 0.2))}


@pytest.mark.parametrize("case", ["normal", "unused", "missing", "empty", "lane_missing", "different_traders",
                                 "bad_version", "list_version", "nan", "bool", "text", "overflow", "extra"])
def test_sector_identity_requires_real_consumed_parameters(case: str) -> None:
    paired = _sector_identity()
    compare = {"sector_calibration": paired}
    if case == "missing":
        compare.clear()
    elif case == "empty":
        paired.clear()
    elif case == "lane_missing":
        paired.pop("incumbent")
    elif case == "different_traders":
        paired["incumbent"] = {"stable": {"status": "unused"}}
    else:
        lane = _require_object(paired["incumbent"])
        node = _require_object(lane["trend"])
        if case == "unused":
            node = {"status": "unused"}
        elif case in {"bad_version", "list_version"}:
            node["binding_version"] = "unknown" if case == "bad_version" else []
        elif case in {"nan", "bool", "text", "overflow"}:
            node["heat_strength_high"] = {"nan": float("nan"), "bool": True, "text": "0.8", "overflow": 10**400}[case]
        elif case == "extra":
            node["unused"] = 1
        lane["trend"] = node
        paired["incumbent"] = lane
    assert bool(resolve_policy_raw_sector_calibration_digest(compare)) is (case in {"normal", "unused"})


def test_daily_sector_identity_requires_every_date_in_persisted_execution_axis() -> None:
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _shared_execution_identity

    execution = _shared_execution_identity()
    transitions = _require_object_rows(execution["transition_market_identities"])
    days = [str(transitions[0]["plan_date"]), *(str(row["execution_date"]) for row in transitions)]
    archive = {
        "model_version_id": "sector_env_calibration_20260609_013000_1_1",
        "manifest_sha256": "a" * 64,
        "fit_end": "2026-06-08",
        "published_at": "2026-06-09T10:00:00+08:00",
        "heat_strength_high": 0.2,
        "heat_strength_low": -0.2,
    }
    timeline = dict.fromkeys(days, archive)
    sector = {
        lane: {"trend": {"binding_version": "legacy_runtime_plan_date_v1", "by_plan_date": timeline}}
        for lane in ("challenger", "incumbent")
    }
    result = {
        "compare_window_start": days[1],
        "compare_window_end": days[-1],
        "shared_execution_condition_identity": execution,
        "sector_calibration": sector,
    }
    digest = resolve_policy_raw_sector_calibration_digest(result)
    assert digest == resolve_policy_raw_sector_calibration_digest({"replay_trading_days": days, "sector_calibration": sector})
    assert digest
    timeline.pop(days[5])
    assert not resolve_policy_raw_sector_calibration_digest(result)


@pytest.mark.parametrize("case", ["same", "changed", "seed2", "prior_changed", "missing_prior", "legacy", "failed_write"])
def test_sector_identity_binding_survives_resume_and_rejects_changed_seed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str,
) -> None:
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_lane_identity,
        resolve_policy_raw_sidecar_lane_identity,
    )

    path = tmp_path / "request.json"
    path.write_text("{}", encoding="utf-8")
    payload: dict[str, object] = {}
    identity = _sector_identity()
    if case == "legacy":
        output = tmp_path / "generated_plans" / "incumbent"
        output.mkdir(parents=True)
        (output / "old.json").write_text("{}")
        with pytest.raises(ValueError, match="legacy_outputs_without_sector_calibration_identity"):
            bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity, field="sector_calibration")
        assert path.read_text() == "{}"
        return
    if case == "failed_write":
        def fail(*_args: object, **_kwargs: object) -> None:
            raise OSError("isolated_sector_write_failure")
        with monkeypatch.context() as patched:
            patched.setattr(AtomicFileWriter, "write_text", fail)
            with pytest.raises(OSError, match="isolated_sector_write_failure"):
                bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity, field="sector_calibration")
        assert path.read_text() == "{}" and payload == {}
    bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity, field="sector_calibration")
    saved = path.read_bytes()
    if case == "changed":
        changed = deepcopy(identity)
        lane = _require_object(changed["incumbent"])
        node = _require_object(lane["trend"])
        node["heat_strength_high"] = 0.8
        changed["incumbent"] = {"trend": node}
        with pytest.raises(ValueError, match="policy_raw_sector_calibration_identity_mismatch"):
            bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=changed, field="sector_calibration")
    elif case in {"seed2", "prior_changed", "missing_prior"}:
        prior_identity = deepcopy(identity)
        if case == "prior_changed":
            prior_identity["incumbent"] = {"trend": {"status": "unused"}}
        prior = {"policy_raw_compare": {"sector_calibration": prior_identity} if case != "missing_prior" else {}}
        if case == "seed2":
            fresh = tmp_path / "seed2.json"
            inherited = resolve_policy_raw_sidecar_lane_identity(request_path=fresh, prior=prior, field="sector_calibration")
            assert inherited == identity
            fresh.write_text(json.dumps({"sector_calibration": inherited}))
            assert bind_policy_raw_lane_identity(request_path=fresh, request_payload={}, identities=identity, field="sector_calibration") == identity
        else:
            with pytest.raises(ValueError, match="sector_calibration_identity"):
                resolve_policy_raw_sidecar_lane_identity(request_path=path, prior=prior, field="sector_calibration")
    else:
        for _ in range(2):
            assert bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity, field="sector_calibration") == identity
    assert path.read_bytes() == saved


@pytest.mark.parametrize("case", [
    "normal", "disabled", "missing", "empty", "missing_lane", "empty_lane", "different_traders",
    "unknown_trader", "unknown_lane", "missing_model", "bad_date", "reversed_date", "bad_sha",
    "bad_contract", "bad_stage", "empty_pandas", "zero_rows", "bool_rows", "nonfinite_rows",
    "inconsistent_columns", "extra_field", "disabled_extra",
])
def test_policy_raw_bound_market_env_digest_validates_both_lane_facts(case: str) -> None:
    paired = _bound_market_env_identity()
    challenger = _require_object(paired["challenger"])
    node = _require_object(challenger["trend"])
    frame = _require_object(node["frame"])
    compare: dict[str, object] = {"bound_market_env": paired}
    if case == "disabled":
        paired["challenger"] = {"trend": {"status": "disabled"}}
    elif case == "missing":
        compare.clear()
    elif case == "empty":
        paired.clear()
    elif case == "missing_lane":
        paired.pop("incumbent")
    elif case == "empty_lane":
        paired["incumbent"] = {}
    elif case == "different_traders":
        paired["incumbent"] = {"stable": node}
    elif case == "unknown_trader":
        paired.update({key: {"aggressive": node} for key in ("challenger", "incumbent")})
    elif case == "unknown_lane":
        paired["other"] = paired["incumbent"]
    elif case == "missing_model":
        node.pop("model_version_id")
    elif case == "bad_date":
        node["range_start"] = "2026-99-01"
    elif case == "reversed_date":
        node["range_start"] = "2026-08-01"
    elif case == "bad_sha":
        frame["sha256"] = "g" * 64
    elif case == "bad_contract":
        frame["contract_version"] = "unknown"
    elif case == "bad_stage":
        frame["stage"] = "training"
    elif case == "empty_pandas":
        frame["pandas_version"] = ""
    elif case == "zero_rows":
        frame["row_count"] = 0
    elif case == "bool_rows":
        frame["row_count"] = True
    elif case == "nonfinite_rows":
        frame["row_count"] = float("nan")
    elif case == "inconsistent_columns":
        frame["column_count_max"] = 10
    elif case == "extra_field":
        frame["extra"] = float("inf")
    elif case == "disabled_extra":
        paired["challenger"] = {"trend": {"status": "disabled", "frame": frame}}
    if case not in {"disabled", "empty", "missing", "missing_lane", "unknown_lane", "unknown_trader", "disabled_extra"}:
        node["frame"] = frame
        challenger["trend"] = node
        paired["challenger"] = challenger
    digest = resolve_policy_raw_bound_market_env_digest(compare)
    assert bool(digest) is (case in {"normal", "disabled"})


def test_policy_raw_bound_market_env_digest_is_order_stable_and_content_sensitive() -> None:
    paired = _bound_market_env_identity()
    original = resolve_policy_raw_bound_market_env_digest({"bound_market_env": paired})
    reordered = json.loads(json.dumps(paired, sort_keys=True))
    assert resolve_policy_raw_bound_market_env_digest({"bound_market_env": reordered}) == original
    changed = deepcopy(paired)
    challenger = _require_object(changed["challenger"])
    node = _require_object(challenger["trend"])
    frame = _require_object(node["frame"])
    frame["sha256"] = "c" * 64
    node["frame"] = frame
    challenger["trend"] = node
    changed["challenger"] = challenger
    assert resolve_policy_raw_bound_market_env_digest({"bound_market_env": changed}) != original


@pytest.mark.parametrize(
    ("fit_end", "expected"),
    [("2026-10-11", True), ("2026-10-12", True), ("2026-10-13", False), ("", False)],
)
def test_policy_raw_bound_market_env_digest_requires_pit_model_cutoff(
    fit_end: str,
    expected: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    paired = _bound_market_env_identity()
    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_market_env_model_context",
        lambda version_id: {
            "status": "ready" if fit_end else "invalid",
            "model_version_id": version_id,
            "model_training_sample_end_date": fit_end,
        },
    )
    compare = {
        "bound_market_env": paired,
        "compare_window_start": "2026-10-12",
    }
    digest = resolve_policy_raw_bound_market_env_digest(
        compare,
        evaluation_window_start=compare["compare_window_start"],
    )
    assert bool(digest) is expected


@pytest.mark.parametrize("present", [True, False])
@pytest.mark.parametrize("fairness", ["qualified", "denied", "missing", "nonbool", "incumbent_denied"])
def test_policy_raw_repeat_preliminary_consumes_bound_market_env(
    present: bool, fairness: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare

    monkeypatch.setattr(
        "zservices.market_env.daily_facts_runtime.resolve_market_env_model_context",
        lambda version_id: {
            "status": "ready",
            "model_version_id": version_id,
            "model_training_sample_end_date": "2026-06-09",
            "model_created_at": "2026-06-09T20:00:00+08:00",
        },
    )
    compare = _policy_raw_compare()
    if present:
        compare["bound_market_env"] = _bound_market_env_identity()
    else:
        compare.pop("bound_market_env", None)
    normalized = extract_policy_raw_consensus_identity(compare)
    assert bool(normalized["bound_market_env_content_digest"]) is present
    summary = _require_object(compare["compare_summary"])
    evidence = _require_object(summary["policy_raw_execution_evidence"])
    qualification = _require_object(evidence["fairness_window_qualification"])
    if fairness == "denied":
        qualification["can_be_used_for_replace_decision"] = False
    elif fairness == "missing":
        qualification.pop("can_be_used_for_replace_decision")
    elif fairness == "nonbool":
        qualification["can_be_used_for_replace_decision"] = "false"
    elif fairness == "incumbent_denied":
        compare["incumbent_policy_raw_execution_evidence"] = {"fairness_window_qualification": {
            "can_be_used_for_replace_decision": False,
        }}
    evidence["fairness_window_qualification"] = qualification
    summary["policy_raw_execution_evidence"] = evidence
    compare["compare_summary"] = summary
    result = {"success": True, "promotion_decision": {"policy_raw_compare": compare}}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"as_of_date": "2026-06-10", "metadata": {"as_of_date": "2026-06-10"}}), encoding="utf-8")
    result["manifest_path"] = str(manifest)
    # The canonical qualification owns the current fact; legacy nested
    # fairness mutations cannot alter the preliminary result.
    assert primary_policy_raw_repeat_preliminary_passed(result=result) is present


def test_policy_raw_market_env_binding_preserves_first_read_and_failed_retry(tmp_path: Path) -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_lane_identity,
        resolve_policy_raw_sidecar_lane_identity,
    )

    request = tmp_path / "request.json"
    request.write_text(json.dumps({"trace_id": "isolated"}), encoding="utf-8")
    identity = _bound_market_env_identity()
    assert resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=None) == {}
    payload: dict[str, object] = {"trace_id": "isolated"}
    first = bind_policy_raw_lane_identity(request_path=request, request_payload=payload, identities=identity)
    original = request.read_bytes()
    assert first == identity == payload["bound_market_env"]
    assert json.loads(original)["trace_id"] == "isolated"
    first.clear()
    assert resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=None) == identity
    # A failed lane can leave partial outputs; its already-bound request remains reusable.
    output = tmp_path / "generated_plans" / "incumbent"
    output.mkdir(parents=True)
    (output / "partial.json").write_text("{}", encoding="utf-8")
    assert bind_policy_raw_lane_identity(request_path=request, request_payload=payload, identities=identity) == identity
    assert request.read_bytes() == original
    changed = _bound_market_env_identity()
    changed["challenger"] = {"trend": {"status": "disabled"}}
    with pytest.raises(ValueError, match="policy_raw_bound_market_env_identity_mismatch"):
        bind_policy_raw_lane_identity(request_path=request, request_payload=payload, identities=changed)
    assert request.read_bytes() == original
    assert bind_policy_raw_lane_identity(request_path=request, request_payload=payload, identities=identity) == identity


@pytest.mark.parametrize("case", ["inherit", "existing_same", "existing_conflict", "prior_missing", "prior_invalid"])
def test_policy_raw_market_env_binding_inherits_prior_without_live_rebinding(tmp_path: Path, case: str) -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import resolve_policy_raw_sidecar_lane_identity

    request = tmp_path / "request.json"
    identity = _bound_market_env_identity()
    prior: dict[str, object] = {"policy_raw_compare": {"bound_market_env": identity}}
    if case == "prior_missing":
        prior = {}
    elif case == "prior_invalid":
        prior = {"policy_raw_compare": {"bound_market_env": {}}}
    if case in {"existing_same", "existing_conflict"}:
        existing = deepcopy(identity)
        if case == "existing_conflict":
            existing["challenger"] = {"trend": {"status": "disabled"}}
        request.write_text(json.dumps({"bound_market_env": existing}), encoding="utf-8")
    before = request.read_bytes() if request.exists() else None
    if case == "existing_conflict":
        with pytest.raises(ValueError, match="policy_raw_existing_bound_market_env_identity_mismatch"):
            resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=prior)
    elif case in {"prior_missing", "prior_invalid"}:
        with pytest.raises(ValueError, match="policy_raw_prior_bound_market_env_identity_invalid"):
            resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=prior)
    else:
        resolved = resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=prior)
        assert resolved == identity
        resolved.clear()
        assert _require_object(prior["policy_raw_compare"])["bound_market_env"] == identity
    assert (request.read_bytes() if request.exists() else None) == before


@pytest.mark.parametrize("case", ["empty", "invalid", "non_object", "legacy_default", "legacy_explicit", "bad_current_input"])
def test_policy_raw_market_env_binding_rejects_unproven_inputs_without_writing(tmp_path: Path, case: str) -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import (
        bind_policy_raw_lane_identity,
        resolve_policy_raw_sidecar_lane_identity,
    )

    request = tmp_path / "request.json"
    content: object = {}
    expected = "policy_raw_existing_bound_market_env_identity_invalid"
    if case == "empty":
        content = {"bound_market_env": {}}
    elif case == "invalid":
        content = {"bound_market_env": {"challenger": {"trend": {"status": "unknown"}}}}
    elif case == "non_object":
        content = []
        expected = "policy_raw_existing_request_invalid"
    elif case in {"legacy_default", "legacy_explicit"}:
        root = tmp_path / "generated_plans" / "challenger" if case == "legacy_default" else tmp_path / "custom_plans"
        root.mkdir(parents=True)
        (root / "old.json").write_text("{}", encoding="utf-8")
        content = {} if case == "legacy_default" else {"generated_plan_root_base": str(root)}
        expected = "policy_raw_legacy_outputs_without_bound_market_env_identity"
    request.write_text(json.dumps(content), encoding="utf-8")
    before = request.read_bytes()
    if case == "bad_current_input":
        with pytest.raises(ValueError, match="policy_raw_bound_market_env_identity_invalid"):
            bind_policy_raw_lane_identity(request_path=request, request_payload={}, identities={})
    else:
        with pytest.raises(ValueError, match=expected):
            resolve_policy_raw_sidecar_lane_identity(request_path=request, prior=None)
        with pytest.raises(ValueError, match=expected):
            bind_policy_raw_lane_identity(request_path=request, request_payload={}, identities=_bound_market_env_identity())
    assert request.read_bytes() == before


def test_policy_raw_market_env_new_oos_request_captures_its_own_group(tmp_path: Path) -> None:
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_lane_identity

    identity = _bound_market_env_identity()
    other = deepcopy(identity)
    other["incumbent"] = {"trend": {"status": "disabled"}}
    for name, binding in (("training_overlap", identity), ("new_oos", other)):
        root = tmp_path / name
        root.mkdir()
        path = root / "request.json"
        path.write_text("{}", encoding="utf-8")
        assert bind_policy_raw_lane_identity(request_path=path, request_payload={}, identities=binding) == binding
    assert json.loads((tmp_path / "training_overlap" / "request.json").read_text())["bound_market_env"] == identity
    assert json.loads((tmp_path / "new_oos" / "request.json").read_text())["bound_market_env"] == other


def test_policy_raw_market_env_failed_write_releases_lock_and_can_retry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zinfra.utils.atomic_file_writer import AtomicFileWriter
    from zinfra.utils.process_lock import try_acquire_process_lock
    from zservices.training.rl_training_runtime_training_setup_helpers import bind_policy_raw_lane_identity

    path = tmp_path / "request.json"
    path.write_text("{}", encoding="utf-8")
    payload: dict[str, object] = {}
    identity = _bound_market_env_identity()

    def fail(*_args: object, **_kwargs: object) -> None:
        raise OSError("isolated_write_failure")

    with monkeypatch.context() as patch:
        patch.setattr(AtomicFileWriter, "write_text", fail)
        with pytest.raises(OSError, match="isolated_write_failure"):
            bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity)
    assert path.read_text() == "{}" and payload == {}
    lock = try_acquire_process_lock(path=str(path.with_suffix(".risk.lock")))
    assert lock is not None
    lock.release()
    assert bind_policy_raw_lane_identity(request_path=path, request_payload=payload, identities=identity) == identity


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_object_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_object(row) for row in value]


def test_formal_repeat_plan_defers_seed1_registry_write_until_seed2_consensus() -> None:
    plan = build_training_repeat_plan(
        trader_type="opportunistic",
        mode="formal",
        base_seed=7,
        metadata={
            "formal_repeat_runs": 2,
            "formal_repeat_selection_mode": "same_pool",
        },
        repeat_group_id="batch:opportunistic:formal",
    )

    first = _require_object(plan[0]["extra_metadata"])
    second = _require_object(plan[1]["extra_metadata"])
    assert first["registry_write_enabled"] is False
    assert first["formal_repeat_confirmation_required"] is True
    assert first["formal_repeat_promotion_final"] is False
    assert second["formal_repeat_confirmation_required"] is True
    assert second["formal_repeat_promotion_final"] is True
    assert second["registry_write_enabled"] is True


def test_single_formal_repeat_cannot_write_incumbent_registry() -> None:
    plan = build_training_repeat_plan(
        trader_type="stable",
        mode="formal",
        base_seed=7,
        metadata={"formal_repeat_runs": 1},
        repeat_group_id="batch:stable:formal",
    )

    metadata = _require_object(plan[0]["extra_metadata"])
    assert metadata["registry_write_enabled"] is False
    assert metadata["registry_write_disabled_reason"] == "formal_requires_cross_seed_confirmation"


def test_formal_repeat_plan_rejects_third_seed() -> None:
    with pytest.raises(ValueError, match="formal_repeat_runs_must_be_one_or_two"):
        build_training_repeat_plan(
            trader_type="trend",
            mode="formal",
            base_seed=7,
            metadata={"formal_repeat_runs": 3},
            repeat_group_id="batch:trend:formal",
        )


def test_relative_cross_seed_prior_preserves_repeat_total(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "metadata": {
                    "trader_type": "trend",
                    "as_of_date": "2026-08-14",
                    "seed": 7,
                    "repeat_group_id": "batch:trend:formal",
                    "repeat_index": 1,
                    "repeat_total": 2,
                    "candidate_snapshot_path": "runtime_data/candidate_history/2026-08-14.json",
                    "candidate_snapshot_as_of_date": "2026-08-14",
                }
            }
        ),
        encoding="utf-8",
    )

    prior = build_relative_cross_seed_prior(
        result={
            "run_id": "prior-run",
            "artifact_id": "prior-artifact",
            "trader_type": "trend",
            "manifest_path": str(manifest_path),
            "promotion_decision": {
                "incumbent_artifact_id": "incumbent-artifact",
                "policy_raw_compare": {"status": "ready", "winner": "challenger"},
            },
        },
        manifest=json.loads(manifest_path.read_text(encoding="utf-8")),
    )

    identity = _require_object(prior["identity"])
    assert identity["repeat_total"] == 2


@pytest.mark.parametrize("summary_kind", ["oos", "internal_overlap", "missing", "empty", "null", "invalid"])
def test_relative_cross_seed_prior_binds_summary_to_current_policy_raw_report(summary_kind: str) -> None:
    from tests.zservices.training.rl_training_runtime_gate_extracted_tests import _policy_raw_compare

    cutoff = "2026-08-14"
    old_temporal: dict[str, object] = {
        "status": "research_current_overlap", "challenger_training_as_of_date": cutoff,
        "compare_window_start": "2026-07-13", "compare_window_end": cutoff,
        "can_be_used_for_replace_decision": False,
    }
    old_summary: dict[str, object] = {
        "evaluation_target_source": "policy_raw_seat_local",
        "promotion_metric_scope": "overlap_diagnostic",
        "temporal_oos_qualification": old_temporal,
    }
    compare = _policy_raw_compare(
        training_as_of_date=cutoff, compare_window_start="2026-08-17", compare_window_end="2026-09-18",
    )
    current_summary = _require_object(compare["compare_summary"])
    if summary_kind == "internal_overlap":
        current_summary["temporal_oos_qualification"] = deepcopy(old_temporal)
    compare["compare_summary"] = current_summary
    if summary_kind == "missing":
        compare.pop("compare_summary")
    elif summary_kind == "empty":
        compare["compare_summary"] = {}
    elif summary_kind == "null":
        compare["compare_summary"] = None
    elif summary_kind == "invalid":
        compare["compare_summary"] = [current_summary]
    result: dict[str, object] = {
        "manifest_path": "runtime_data/training_runs/seed1/manifest.json", "trader_type": "trend",
        "run_id": "seed1", "artifact_id": "candidate",
        "promotion_decision": {"incumbent_artifact_id": "incumbent", "policy_raw_compare": compare},
    }
    manifest: dict[str, object] = {"metadata": {
        "as_of_date": cutoff, "repeat_group_id": "group", "candidate_snapshot_path": "frozen.json",
        "candidate_snapshot_as_of_date": cutoff, "compare_summary": old_summary,
    }}
    source_result = deepcopy(result)
    source_manifest = deepcopy(manifest)

    prior = build_relative_cross_seed_prior(result=result, manifest=manifest)

    actual_summary = prior["challenger_compare_summary"]
    assert isinstance(actual_summary, dict)
    expected_summary = current_summary if summary_kind in {"oos", "internal_overlap"} else old_summary
    assert actual_summary == expected_summary
    assert actual_summary is not expected_summary
    prior_compare = _require_object(prior["policy_raw_compare"])
    assert _resolve_formal_temporal_oos_status(
        actual_summary, training_as_of_date=cutoff, policy_raw_compare=prior_compare,
    ) == "ok"
    assert result == source_result
    assert manifest == source_manifest
    # Keep the existing shallow-copy boundary: adding prior-only annotations
    # cannot annotate either source report or mutate the historical manifest.
    actual_summary["prior_only_annotation"] = True
    assert result == source_result
    assert manifest == source_manifest


def test_repeat_summary_counts_only_registry_committed_promotion() -> None:
    summary = summarize_training_repeat_results(
        repeat_plan=[{"repeat_index": 2}],
        repeat_results=[
            {
                "repeat_index": 2,
                "result": {
                    "success": True,
                    "registry_write_applied": False,
                    "promotion_decision": {"decision": "promote"},
                },
            }
        ],
    )

    assert summary["successful_runs"] == 1
    assert summary["promoted_runs"] == 0


def test_diagnostic_formal_repeat_plan_never_enables_registry_write() -> None:
    plan = build_training_repeat_plan(
        trader_type="opportunistic",
        mode="formal",
        base_seed=7,
        metadata={
            "formal_repeat_runs": 2,
            "training_release_lane": "research_only",
            "diagnostic_only": True,
            "research_only": True,
        },
        repeat_group_id="batch:opportunistic:formal",
    )

    first = _require_object(plan[0]["extra_metadata"])
    second = _require_object(plan[1]["extra_metadata"])
    assert first["registry_write_enabled"] is False
    assert second["registry_write_enabled"] is False
    assert second["registry_write_disabled_reason"] == (
        "diagnostic_or_research_schedule_forbids_registry_write"
    )


def test_build_repeat_candidate_report_from_training_result_reads_compare_fields() -> None:
    result = {
        "artifact_id": "artifact_1",
        "manifest_path": "/tmp/manifest_1.json",
        "promotion_decision": {
            "challenger_compare_score": 0.42,
        },
        "metrics": {
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": True,
                    "evidence_gate_passed": True,
                    "profitability_mean": 0.12,
                    "profitability_after_fee": 0.09,
                    "max_drawdown_mean": -0.08,
                }
            }
        },
    }

    out = build_repeat_candidate_report_from_training_result(trader_type="stable", result=result)

    assert out["artifact_id"] == "artifact_1"
    assert out["manifest_path"] == "/tmp/manifest_1.json"
    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True
    assert out["compare_score"] == 0.42
    assert _require_object(out["metrics"])["profitability_after_fee"] == 0.09


def test_build_repeat_candidate_report_uses_top_level_evidence_gate() -> None:
    result = {
        "artifact_id": "artifact_1",
        "manifest_path": "/tmp/manifest_1.json",
        "evidence_gate": {"passed": True},
        "metrics": {
            "compare": {
                "challenger_summary": {
                    "quality_gate_passed": True,
                }
            }
        },
    }

    out = build_repeat_candidate_report_from_training_result(trader_type="stable", result=result)

    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True


def test_build_repeat_candidate_report_from_training_result_rehydrates_manifest_compare_fields(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "run_manifest",
                "trader_type": "stable",
                "stages": {"artifact": {"artifact_id": "artifact_manifest"}},
                "metrics": {
                    "evidence_gate": {"passed": True},
                },
                "metadata": {
                    "compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_mean": 0.14,
                        "profitability_after_fee": 0.11,
                        "max_drawdown_mean": -0.07,
                    },
                    "promotion_decision": {
                        "challenger_compare_score": 0.51,
                        "decision": "promote",
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = build_repeat_candidate_report_from_training_result(
        trader_type="stable",
        result={
            "manifest_path": str(manifest_path),
            "success": False,
            "error": "stale_error",
        },
    )

    assert out["run_id"] == "run_manifest"
    assert out["artifact_id"] == "artifact_manifest"
    assert out["quality_gate_passed"] is True
    assert out["evidence_gate_passed"] is True
    assert out["compare_score"] == 0.51
    assert _require_object(out["metrics"])["profitability_after_fee"] == 0.11


def test_merge_best_repeat_candidate_reports_prefers_higher_score() -> None:
    current = {
        "stable": {
            "artifact_id": "artifact_old",
            "manifest_path": "/tmp/old.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.31,
            "metrics": {"profitability_after_fee": 0.05, "profitability_mean": 0.08, "max_drawdown_mean": -0.10},
        }
    }
    candidate = {
        "stable": {
            "artifact_id": "artifact_new",
            "manifest_path": "/tmp/new.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.47,
            "metrics": {"profitability_after_fee": 0.07, "profitability_mean": 0.10, "max_drawdown_mean": -0.09},
        }
    }

    merged = merge_best_repeat_candidate_reports(current_best=current, candidate_reports=candidate)

    assert merged["stable"]["artifact_id"] == "artifact_new"
    assert merged["stable"]["continue_source_label"] == "repeat_best_so_far"


def test_merge_best_repeat_candidate_reports_ignores_failed_candidate() -> None:
    current = {
        "trend": {
            "artifact_id": "artifact_good",
            "manifest_path": "/tmp/good.json",
            "quality_gate_passed": True,
            "evidence_gate_passed": True,
            "compare_score": 0.12,
            "metrics": {"profitability_after_fee": 0.03, "profitability_mean": 0.04, "max_drawdown_mean": -0.08},
        }
    }
    candidate = {
        "trend": {
            "artifact_id": "artifact_failed",
            "manifest_path": "/tmp/failed.json",
            "quality_gate_passed": False,
            "evidence_gate_passed": True,
            "compare_score": 0.99,
            "metrics": {"profitability_after_fee": 0.20, "profitability_mean": 0.21, "max_drawdown_mean": -0.04},
        }
    }

    merged = merge_best_repeat_candidate_reports(current_best=current, candidate_reports=candidate)

    assert merged["trend"]["artifact_id"] == "artifact_good"


def test_build_continue_overrides_from_candidate_reports_reads_artifact_and_manifest() -> None:
    overrides = build_continue_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "artifact_trend",
                "manifest_path": "/tmp/trend.json",
                "quality_gate_passed": True,
                "evidence_gate_passed": True,
                "continue_source_label": "formal_repeat_best_so_far",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["force_continue_artifact_id"] == "artifact_trend"
    assert overrides["trend"]["force_continue_manifest_path"] == "/tmp/trend.json"
    assert overrides["trend"]["force_continue_source"] == "formal_repeat_best_so_far"
    assert overrides["trend"]["repeat_selection_mode"] == "same_pool"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_trend_repeat_1"
    assert overrides["trend"]["selection_reuse_required"] is True


def test_build_continue_overrides_from_candidate_reports_requires_quality_and_evidence_gates() -> None:
    overrides = build_continue_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "artifact_trend",
                "manifest_path": "/tmp/trend.json",
                "quality_gate_passed": False,
                "evidence_gate_passed": True,
                "continue_source_label": "formal_repeat_best_so_far",
            },
            "stable": {
                "run_id": "rl_stable_repeat_1",
                "artifact_id": "artifact_stable",
                "manifest_path": "/tmp/stable.json",
                "quality_gate_passed": True,
                "evidence_gate_passed": False,
                "continue_source_label": "formal_repeat_best_so_far",
            },
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides == {}


def test_build_repeat_selection_reuse_overrides_keeps_pool_but_never_model_weights() -> None:
    overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "artifact_id": "challenger_artifact_must_not_propagate",
                "manifest_path": "/tmp/challenger.json",
                "selection_artifact_path": "/tmp/fixed_selection.json",
                "selection_reuse_run_id": "rl_selection_source",
                "quality_gate_passed": False,
                "evidence_gate_passed": False,
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["selection_artifact_path"] == "/tmp/fixed_selection.json"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_selection_source"
    assert overrides["trend"]["selection_reuse_required"] is True
    assert "force_continue_artifact_id" not in overrides["trend"]
    assert "force_continue_manifest_path" not in overrides["trend"]
    assert "force_continue_source" not in overrides["trend"]


def test_build_repeat_selection_reuse_overrides_uses_first_repeat_as_lineage_when_missing() -> None:
    overrides = build_repeat_selection_reuse_overrides_from_candidate_reports(
        trader_reports={
            "trend": {
                "run_id": "rl_trend_repeat_1",
                "selection_artifact_path": "/tmp/fixed_selection.json",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert overrides["trend"]["selection_artifact_path"] == "/tmp/fixed_selection.json"
    assert overrides["trend"]["selection_reuse_run_id"] == "rl_trend_repeat_1"


def test_build_repeat_search_reuse_diagnostics_flags_duplicate_signature() -> None:
    signature = build_repeat_search_signature(
        repeat_seed=42,
        continue_overrides={
            "explorer": {
                "force_continue_artifact_id": "artifact_a",
                "selection_reuse_run_id": "rl_explorer_repeat_1",
            }
        },
        repeat_selection_mode="same_pool",
    )
    out = build_repeat_search_reuse_diagnostics(
        repeat_reports=[
            {"repeat_index": 1, "seed": 42, "search_signature": signature},
            {"repeat_index": 2, "seed": 42, "search_signature": signature},
        ]
    )

    assert out["status"] == "warning"
    assert out["duplicate_signature_count"] == 1
    duplicate_signatures = _require_object_rows(out["duplicate_signatures"])
    assert duplicate_signatures[0]["first_seen_repeat_index"] == 1
    assert duplicate_signatures[0]["repeated_repeat_index"] == 2


def test_build_repeat_search_signature_tracks_selection_mode_and_reuse_run_id() -> None:
    out = build_repeat_search_signature(
        repeat_seed=43,
        continue_overrides={
            "stable": {
                "force_continue_artifact_id": "artifact_stable",
                "selection_reuse_run_id": "rl_stable_repeat_1",
            }
        },
        repeat_selection_mode="same_pool",
    )

    assert out["repeat_seed"] == 43
    assert out["repeat_selection_mode"] == "same_pool"
    assert out["selection_reuse_run_ids"] == {"stable": "rl_stable_repeat_1"}


def test_resolve_training_repeat_selection_mode_marks_single_repeat_same_pool_when_reuse_is_explicit() -> None:
    out = resolve_training_repeat_selection_mode(
        metadata={
            "formal_repeat_selection_mode": "same_pool",
            "selection_reuse_run_id": "rl_trend_baseline_001",
        },
        mode="formal",
        repeat_index=1,
    )

    assert out == "same_pool"


def test_resolve_canonical_repeat_result_prefers_best_repeat_run_id() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_best"},
            "repeat_results": [
                {"repeat_index": 1, "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"}},
                {"repeat_index": 2, "result": {"run_id": "run_best", "manifest_path": "/tmp/best.json"}},
            ],
        }
    )

    assert out["run_id"] == "run_best"
    assert out["manifest_path"] == "/tmp/best.json"


def test_resolve_canonical_repeat_result_prefers_atomic_cross_seed_final() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_seed_1"},
            "repeat_summary": {"best_repeat_run_id": "run_seed_1"},
            "repeat_results": [
                {
                    "repeat_index": 1,
                    "result": {
                        "run_id": "run_seed_1",
                        "promotion_decision": {
                            "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": False,
                        },
                    },
                },
                {
                    "repeat_index": 2,
                    "result": {
                        "run_id": "run_seed_2",
                        "promotion_decision": {
                            "decision": "keep_incumbent",
                            "reason": "policy_raw_challenger_not_winner",
                            "cross_seed_confirmation_required": True,
                            "cross_seed_promotion_final": True,
                        },
                    },
                },
            ],
        }
    )

    assert out["run_id"] == "run_seed_2"
    assert out["promotion_decision"]["reason"] == "policy_raw_challenger_not_winner"


def test_resolve_canonical_repeat_result_falls_back_to_result_when_best_missing() -> None:
    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_missing"},
            "repeat_results": [
                {"repeat_index": 1, "result": {"run_id": "run_other", "manifest_path": "/tmp/other.json"}},
            ],
        }
    )

    assert out["run_id"] == "run_primary"
    assert out["manifest_path"] == "/tmp/primary.json"


def test_resolve_canonical_repeat_result_rehydrates_best_repeat_from_manifest(tmp_path: Path) -> None:
    best_manifest_path = tmp_path / "best_manifest.json"
    best_manifest_path.write_text(
        json.dumps(
            {
                "run_id": "run_best",
                "trader_type": "trend",
                "stages": {"artifact": {"artifact_id": "artifact_best"}},
                "metrics": {
                    "evidence_gate": {"passed": True},
                },
                "metadata": {
                    "registry_write_applied": False,
                    "registry_write_skip_reason": "policy_raw_challenger_not_winner",
                    "compare_summary": {
                        "quality_gate_passed": True,
                        "evidence_gate_passed": True,
                        "profitability_after_fee": 0.13,
                    },
                    "promotion_decision": {
                        "decision": "promote",
                        "challenger_compare_score": 0.63,
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ) + "\n",
        encoding="utf-8",
    )

    out = resolve_canonical_repeat_result(
        batch_node={
            "result": {"run_id": "run_primary", "manifest_path": "/tmp/primary.json"},
            "repeat_summary": {"best_repeat_run_id": "run_best"},
            "repeat_results": [
                {
                    "repeat_index": 1,
                    "result": {
                        "run_id": "run_best",
                        "manifest_path": str(best_manifest_path),
                        "success": False,
                        "error": "stale_error",
                    },
                }
            ],
        }
    )

    assert out["run_id"] == "run_best"
    assert out["artifact_id"] == "artifact_best"
    assert _require_object(out["promotion_decision"])["decision"] == "promote"
    assert _require_object(out["evidence_gate"])["passed"] is True
    assert out["registry_write_applied"] is False
    assert out["registry_write_skip_reason"] == "policy_raw_challenger_not_winner"
