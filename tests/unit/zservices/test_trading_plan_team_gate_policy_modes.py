"""
文件路径：tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py
文件名：test_trading_plan_team_gate_policy_modes.py
文件职责：验证正式 Team Gate 固定等权，以及隔离研究 fair25d 证据的最小契约。
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path

import pytest

from share.contracts.trading_signal_contracts import BUY_QUANTITY_CONTRACT_VERSION
from zservices.trading import (
    stock_selector_config_registry,
    trading_plan_generation_service as service,
)
from zservices.trading.trading_plan_generation_service_modules import (
    trading_plan_generation_service_arbitration_weights as weights_service,
)


@pytest.mark.parametrize("target", ["formal_current", "policy_raw_seat_local"])
@pytest.mark.parametrize("version", [None, "", "legacy", BUY_QUANTITY_CONTRACT_VERSION])
def test_current_fair25d_candidate_requires_current_quantity_contract(target, version) -> None:
    mode = ("policy_raw_order_based_v1" if target == "policy_raw_seat_local" else "formal_current_order_based_v1")
    candidate = {
        "execution_semantics": weights_service.FORMAL_CURRENT_EXECUTION_SEMANTICS,
        "replay_mode": mode,
    }
    if version is not None:
        candidate["buy_quantity_contract_version"] = version
    assert weights_service._has_expected_order_execution_semantics(
        candidate, evaluation_target_source=target,
    ) is (version == BUY_QUANTITY_CONTRACT_VERSION)


@pytest.mark.parametrize(
    ("scopes", "expected_status", "expected_reason"),
    [
        (["named_seat_execution_input_sha256_v2"], "ok", ""),
        (["named_seat_execution_input_sha256_v1"], "rejected", "current_execution_identity_v2_required"),
        (["named_seat_execution_input_sha256_v1", "named_seat_execution_input_sha256_v2"], "rejected", "current_execution_identity_v2_required"),
        (None, "rejected", "current_execution_identity_v2_required"),
    ],
)
def test_current_fair25d_requires_all_execution_days_to_use_v2_identity(
    scopes: list[str] | None,
    expected_status: str,
    expected_reason: str,
) -> None:
    alignment: dict[str, object] = {
        "status": "ok",
        "checked_execution_day_count": 25,
    }
    if scopes is not None:
        alignment["execution_identity_scopes"] = scopes
    result = weights_service._validate_current_v2_execution_identity(
        replay_results={
            "lane_comparability_evidence": {
                "lane_id": "F",
                "actual_execution_alignment": alignment,
            },
        },
        lane_id="F",
        expected_days=25,
    )
    assert result["status"] == expected_status
    if expected_reason:
        assert result["reason"] == expected_reason


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_plan_root(
    *,
    root: Path,
    traders: list[str],
    include_seat_scale: bool = True,
    invalidate_first: bool = False,
) -> None:
    for day_index in range(25):
        day_text = f"2026-01-{day_index + 1:02d}"
        for trader in traders:
            signal: dict[str, object] = {
                "symbol": "000001.SZ",
                "target_position": 0.1,
                "rl_target_position_seat_local": 0.4,
            }
            if include_seat_scale:
                signal["seat_to_account_position_scale"] = 0.25
            payload: dict[str, object] = {
                "plan_metadata": {
                    "as_of_date": day_text,
                    "trader_type": trader,
                    "generator_id": "unit_test",
                },
                "trading_plan": {"status": "success", "orders": []},
                "signals": [signal],
            }
            if invalidate_first and day_index == 0 and trader == traders[0]:
                payload = {"plan_metadata": {}, "trading_plan": {}, "signals": []}
            _write_json(root / day_text / f"trading_plan_{trader}.json", payload)


def test_production_team_gate_is_fixed_equal_seat_and_ignores_retired_inputs() -> None:
    traders = ["stable", "trend", "opportunistic", "explorer"]
    result, diagnostics = service.build_fixed_equal_seat_weights(
        cfg=service.TradingPlanGenerationConfig(),
        trader_types=traders,
    )

    assert result == {trader: pytest.approx(0.25) for trader in traders}
    assert diagnostics["mode"] == "production_equal_seat"
    assert diagnostics["production_budget_version"] == "production_equal_seat_budget_v1"
    assert diagnostics["persisted"] is False
    assert "report_path" not in diagnostics
    assert "market_env_bias" not in diagnostics


def test_research_equal_seat_is_explicit_and_does_not_create_another_budget_policy() -> None:
    result, diagnostics = service.build_fixed_equal_seat_weights(
        cfg=service.TradingPlanGenerationConfig(evaluation_seat_allocation_mode="equal_seat"),
        trader_types=["stable", "trend"],
    )

    assert result == {"stable": 0.5, "trend": 0.5}
    assert diagnostics["mode"] == "research_equal_seat"
    assert diagnostics["evaluation_seat_allocation_mode"] == "equal_seat"


def test_research_fair25d_requires_effective_evidence_for_every_trader() -> None:
    results: dict[str, object] = {
        "stable__25": {"effective_25d_evidence": {"status": "ok"}},
        "explorer__25": {"effective_25d_evidence": {"status": "insufficient"}},
    }
    traders = ["stable", "explorer"]

    assert not weights_service._has_effective_fair25d_evidence(results=results, trader_types=traders)
    results["explorer__25"] = {"effective_25d_evidence": {"status": "ok"}}
    assert weights_service._has_effective_fair25d_evidence(results=results, trader_types=traders)


def test_research_fair25d_resume_requires_persisted_rolling_account_history(tmp_path: Path) -> None:
    history_dir = tmp_path / "rolling" / "account_snapshot_history"
    for day_index in range(25):
        _write_json(
            history_dir / f"2026-01-{day_index + 1:02d}_account_snapshot.json",
            {"status": "ok", "as_of_date": f"2026-01-{day_index + 1:02d}"},
        )
    evidence = {"status": "ok", "account_snapshot_root": str(history_dir.parent)}

    assert weights_service.has_required_rolling_account_evidence(
        rolling_account=evidence,
        required_execution_days=24,
    )
    (history_dir / "2026-01-25_account_snapshot.json").unlink()
    assert not weights_service.has_required_rolling_account_evidence(
        rolling_account=evidence,
        required_execution_days=24,
    )


def test_research_fair25d_plan_contract_accepts_current_minimum(tmp_path: Path) -> None:
    traders = ["stable", "trend"]
    _write_plan_root(root=tmp_path, traders=traders)

    result = weights_service.validate_research_fair25d_plan_contracts(
        plan_root=tmp_path,
        trader_types=traders,
        horizon=25,
        window_end="2026-01-25",
        require_seat_position_scale=True,
    )

    assert result["status"] == "ok"
    assert result["validated_plan_count"] == 50


@pytest.mark.parametrize(
    ("include_seat_scale", "invalidate_first", "expected_reason"),
    [
        (False, False, "research_plan_contract_invalid"),
        (True, True, "research_plan_contract_invalid"),
    ],
)
def test_research_fair25d_plan_contract_rejects_invalid_inputs(
    tmp_path: Path,
    include_seat_scale: bool,
    invalidate_first: bool,
    expected_reason: str,
) -> None:
    traders = ["stable", "trend"]
    _write_plan_root(
        root=tmp_path,
        traders=traders,
        include_seat_scale=include_seat_scale,
        invalidate_first=invalidate_first,
    )

    result = weights_service.validate_research_fair25d_plan_contracts(
        plan_root=tmp_path,
        trader_types=traders,
        horizon=25,
        window_end="2026-01-25",
        require_seat_position_scale=True,
    )

    assert result["status"] == "rejected"
    assert result["reason"] == expected_reason


def test_current_policy_raw_fair25d_resolver_ignores_noncanonical_runtime_channel(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        weights_service,
        "_current_research_fair25d_request_fingerprint",
        lambda **_kwargs: "fixture-fingerprint",
    )
    request: dict[str, object] = {
        "evaluation_target_source": "policy_raw_seat_local",
        "evaluation_seat_allocation_mode": "equal_seat",
        "replay_mode": "rebuild_all_with_current_incumbents",
        "horizons": [25],
        "trader_types": ["stable", "trend", "opportunistic", "explorer"],
        "account_snapshot_root": "runtime_data/research_accounts/cash_200000_current",
        "snapshot_root": "runtime_data/research_current_selector_snapshots/current",
    }
    runtime_payload: dict[str, object] = {
        "status": "ok",
        "phase": "finished",
        "alignment_mode": "formal-current",
        "request": request,
        "request_fingerprint": "fixture-fingerprint",
    }
    runtime_root = tmp_path / "runtime_data"
    canonical_path = runtime_root / (
        "production_aligned_replay_runtime__"
        "research_current_incumbents_policy_raw_fair25d_20260908_200kacct.json"
    )
    _write_json(canonical_path, runtime_payload)
    monkeypatch.setattr(
        stock_selector_config_registry,
        "resolve_current_stock_selector_activation",
        lambda: {"status": "ok"},
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.validate_stock_selection_snapshot_time_alignment",
        lambda **_kwargs: {"status": "rejected", "reason": "canonical_candidate_seen"},
    )

    canonical_result = weights_service.resolve_current_research_fair25d_evidence(
        as_of_date="2026-09-08",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        evaluation_target_source="policy_raw_seat_local",
    )
    assert canonical_result["reason"] == "canonical_candidate_seen"

    canonical_path.unlink()
    noncanonical_path = runtime_root / (
        "production_aligned_replay_runtime__"
        "research_current_incumbents_policy_raw_fair25d_20260908_r1.json"
    )
    _write_json(noncanonical_path, runtime_payload)

    noncanonical_result = weights_service.resolve_current_research_fair25d_evidence(
        as_of_date="2026-09-08",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        evaluation_target_source="policy_raw_seat_local",
    )
    assert noncanonical_result == {
        "status": "missing",
        "reason": "research_current_incumbents_policy_raw_fair25d_missing",
        "evaluation_target_source": "policy_raw_seat_local",
    }


def test_current_fair25d_prefers_validated_window_over_runtime_recency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(stock_selector_config_registry, "resolve_current_stock_selector_activation", lambda: {"status": "ok"})
    monkeypatch.setattr(weights_service, "_current_research_fair25d_request_fingerprint", lambda **_: "frozen")
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.validate_stock_selection_snapshot_time_alignment",
        lambda **_: {"status": "ok"},
    )
    monkeypatch.setattr(weights_service, "validate_research_fair25d_plan_contracts", lambda **_: {"status": "ok"})
    qualification = {"status": "ok", "can_be_used_for_replace_decision": True}
    for day, finished_at, modified in (("09", "16", 2), ("13", "14", 1)):
        window_end = f"2026-11-{day}"
        channel = f"research_current_incumbents_policy_raw_fair25d_202611{day}_200kacct"
        runtime = Path("runtime_data") / f"production_aligned_replay_runtime__{channel}.json"
        replay_path = tmp_path / f"replay-{day}.json"
        scorecard_path = tmp_path / f"scorecard-{day}.json"
        identity = {"runtime_channel": channel, "request_fingerprint": "frozen", "run_id": f"run-{day}"}
        _write_json(runtime, {
            **identity, "status": "ok", "phase": "finished", "alignment_mode": "formal-current",
            "finished_at": f"2026-11-{finished_at}T04:00:00+08:00",
            "report_last_path": str(replay_path),
            "request": {
                "evaluation_target_source": "policy_raw_seat_local",
                "evaluation_seat_allocation_mode": "equal_seat",
                "replay_mode": "rebuild_all_with_current_incumbents",
                "horizons": [25], "end_date": window_end, "account_snapshot_root": f"account-{day}",
            },
        })
        os.utime(runtime, (modified, modified))
        _write_json(replay_path, {**identity, "status": "ok", "results": {
            "replay_window_coverage_facts": qualification,
            "current_incumbents_plan_alignment": qualification,
            "backfill": {"rolling_research_account": {"status": "ok", "execution_day_count": 25}},
            "effective_plan_root": str(tmp_path / "plans"),
            "lane_comparability_evidence": {"lane_id": "R", "actual_execution_alignment": {
                "status": "ok", "checked_execution_day_count": 25,
                "execution_identity_scopes": ["named_seat_execution_input_sha256_v2"],
            }},
            "offline_eval_replay": {"items": [{
                "status": "ok", "window_end": window_end,
                "artifacts": {"research_snapshot": str(scorecard_path)},
            }]},
        }})
        _write_json(scorecard_path, {
            "inputs": {"artifact_identity": "research_policy_raw_protected"},
            "results": {"stable__25": {"effective_25d_evidence": {"status": "ok"}, "candidate": {
                "execution_semantics": weights_service.FORMAL_CURRENT_EXECUTION_SEMANTICS,
                "replay_mode": "policy_raw_order_based_v1",
                "buy_quantity_contract_version": BUY_QUANTITY_CONTRACT_VERSION,
            }}},
        })

    def resolve(as_of_date: str) -> dict[str, object]:
        return weights_service.resolve_current_research_fair25d_evidence(
            as_of_date=as_of_date, trader_types=["stable"], evaluation_target_source="policy_raw_seat_local",
        )

    assert resolve("2026-11-20")["window_end"] == "2026-11-13"
    assert resolve("2026-11-12")["window_end"] == "2026-11-09"
    _write_json(tmp_path / "scorecard-13.json", {"inputs": {"artifact_identity": "unknown"}})
    assert resolve("2026-11-20")["window_end"] == "2026-11-09"


def test_research_replay_reader_uses_bound_history_when_last_is_overwritten(tmp_path: Path) -> None:
    history_dir = tmp_path / "history"
    history_dir.mkdir()
    run_id = "production_aligned_replay_success"
    fingerprint = "frozen-fingerprint"
    channel = "research_current_incumbents_policy_raw_fair25d_20260908_200kacct"
    trace_id = "successful-run-trace"
    history_path = history_dir / f"2026-09-08_{fingerprint}_{run_id}.json"
    history_payload = {
        "status": "ok",
        "run_id": run_id,
        "request_fingerprint": fingerprint,
        "runtime_channel": channel,
        "trace_id": trace_id,
    }
    _write_json(history_path, history_payload)
    last_path = tmp_path / "mutable-last.json"
    _write_json(
        last_path,
        {
            "status": "error",
            "run_id": "later-failed-run",
            "request_fingerprint": fingerprint,
            "runtime_channel": channel,
            "trace_id": "later-failed-trace",
        },
    )
    runtime_payload: dict[str, object] = {
        "run_id": run_id,
        "request_fingerprint": fingerprint,
        "runtime_channel": channel,
        "trace_id": trace_id,
        "request": {"end_date": "2026-09-08"},
        "report_history_dir": str(history_dir),
        "report_last_path": str(last_path),
    }

    resolved = weights_service._read_bound_research_replay_report(runtime_payload)

    assert resolved == (history_path, history_payload)


def test_research_replay_reader_rejects_last_with_different_runtime_identity(tmp_path: Path) -> None:
    last_path = tmp_path / "mutable-last.json"
    _write_json(
        last_path,
        {
            "status": "ok",
            "run_id": "later-run",
            "request_fingerprint": "fingerprint",
            "runtime_channel": "channel",
            "trace_id": "later-trace",
        },
    )

    resolved = weights_service._read_bound_research_replay_report(
        {
            "run_id": "successful-run",
            "request_fingerprint": "fingerprint",
            "runtime_channel": "channel",
            "trace_id": "successful-trace",
            "report_last_path": str(last_path),
        }
    )

    assert resolved is None


def test_fair25d_fingerprint_mismatch_reports_missing_bound_report_separately(
    tmp_path: Path,
) -> None:
    last_path = tmp_path / "mutable-last.json"
    _write_json(
        last_path,
        {
            "run_id": "later-run",
            "request_fingerprint": "recorded",
            "runtime_channel": "channel",
            "trace_id": "later-trace",
        },
    )

    result = weights_service._classify_research_fair25d_fingerprint_mismatch(
        runtime_payload={
            "run_id": "successful-run",
            "request_fingerprint": "recorded",
            "runtime_channel": "channel",
            "trace_id": "successful-trace",
            "report_last_path": str(last_path),
        },
        request={"trader_types": ["stable"]},
        recorded_fingerprint="recorded",
        expected_fingerprint="expected",
    )

    assert result["reason"] == "research_fair25d_bound_replay_report_unavailable"
    assert result["current_incumbents_match_frozen"] is False


def test_fair25d_fingerprint_mismatch_distinguishes_contract_upgrade(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replay_path = tmp_path / "replay.json"
    _write_json(
        replay_path,
        {
            "run_id": "run-1",
            "request_fingerprint": "legacy-contract-fingerprint",
            "runtime_channel": "channel-1",
            "trace_id": "trace-1",
            "results": {"current_incumbents_snapshot": {"stock_selector": {"version_id": "v1"}}},
        },
    )
    monkeypatch.setattr(
        weights_service,
        "_research_fair25d_request_fingerprint",
        lambda **_kwargs: "current-contract-fingerprint",
    )

    result = weights_service._classify_research_fair25d_fingerprint_mismatch(
        runtime_payload={
            "run_id": "run-1",
            "request_fingerprint": "legacy-contract-fingerprint",
            "runtime_channel": "channel-1",
            "trace_id": "trace-1",
            "report_last_path": str(replay_path),
        },
        request={"trader_types": ["stable"]},
        recorded_fingerprint="legacy-contract-fingerprint",
        expected_fingerprint="current-contract-fingerprint",
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "research_fair25d_request_fingerprint_contract_mismatch"
    assert result["current_incumbents_match_frozen"] is True


def test_fair25d_fingerprint_mismatch_keeps_incumbent_change_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    replay_path = tmp_path / "replay.json"
    _write_json(
        replay_path,
        {
            "run_id": "run-2",
            "request_fingerprint": "recorded-fingerprint",
            "runtime_channel": "channel-2",
            "trace_id": "trace-2",
            "results": {"current_incumbents_snapshot": {"stock_selector": {"version_id": "v1"}}},
        },
    )
    monkeypatch.setattr(
        weights_service,
        "_research_fair25d_request_fingerprint",
        lambda **_kwargs: "frozen-incumbents-fingerprint",
    )

    result = weights_service._classify_research_fair25d_fingerprint_mismatch(
        runtime_payload={
            "run_id": "run-2",
            "request_fingerprint": "recorded-fingerprint",
            "runtime_channel": "channel-2",
            "trace_id": "trace-2",
            "report_last_path": str(replay_path),
        },
        request={"trader_types": ["stable"]},
        recorded_fingerprint="recorded-fingerprint",
        expected_fingerprint="current-incumbents-fingerprint",
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "research_fair25d_current_incumbents_fingerprint_mismatch"
    assert result["current_incumbents_match_frozen"] is False


def test_current_fair25d_reports_missing_bound_report_before_stale_candidate_reason(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runtime_root = tmp_path / "runtime_data"
    runtime_root.mkdir()
    request = {
        "evaluation_target_source": "formal_current",
        "evaluation_seat_allocation_mode": "equal_seat",
        "replay_mode": "rebuild_all_with_current_incumbents",
        "horizons": [25],
        "account_snapshot_root": "runtime_data/research_accounts/current",
        "end_date": "2026-11-09",
    }
    runtime_path = runtime_root / (
        "production_aligned_replay_runtime__"
        "research_current_incumbents_fair25d_20261109_200kacct.json"
    )
    _write_json(
        runtime_path,
        {
            "run_id": "run-without-report",
            "status": "ok",
            "phase": "finished",
            "runtime_channel": "research_current_incumbents_fair25d_20261109_200kacct",
            "alignment_mode": "formal-current",
            "request_fingerprint": "current-fingerprint",
            "request": request,
            "report_history_dir": str(runtime_root / "missing-history"),
            "report_last_path": str(runtime_root / "missing-report.json"),
        },
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        stock_selector_config_registry,
        "resolve_current_stock_selector_activation",
        lambda: {"status": "ok"},
    )
    monkeypatch.setattr(
        weights_service,
        "_current_research_fair25d_request_fingerprint",
        lambda **_kwargs: "current-fingerprint",
    )
    monkeypatch.setattr(
        "zservices.trading.replay.index_service.validate_stock_selection_snapshot_time_alignment",
        lambda **_kwargs: {"status": "ok"},
    )

    result = weights_service.resolve_current_research_fair25d_evidence(
        as_of_date="2026-11-09",
        trader_types=["stable", "trend", "opportunistic", "explorer"],
        evaluation_target_source="formal_current",
    )

    assert result["status"] == "rejected"
    assert result["reason"] == "research_fair25d_bound_replay_report_unavailable"
    assert result["runtime_path"] == Path("runtime_data").joinpath(runtime_path.name).as_posix()
