"""
文件路径：tests/unit/zservices/production_aligned_replay_service_tail_tests.py
文件名：production_aligned_replay_service_tail_tests.py
文件职责：承接 production_aligned_replay_service 的账户快照根、resume、research runtime 路径等尾部场景测试，降低主测试文件长度。
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tests.unit.zservices.production_aligned_replay_test_helpers import write_plan_file


def _require_json_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    result: dict[str, object] = {}
    for key, item in value.items():
        assert isinstance(key, str)
        result[key] = item
    return result


def _require_json_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_require_json_dict(item) for item in value]


def _write_replay_plan_file(plan_root: Path, day: str, trader_type: str) -> None:
    write_plan_file(plan_root, day, trader_type)


def test_production_aligned_replay_default_horizons_use_fair25d() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    assert svc._normalize_horizons(None) == [25]


def test_research_fair25d_retry_channel_preserves_canonical_suffix() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    channel = "research_current_incumbents_policy_raw_fair25d_20261023_r5_200kacct"
    assert len(channel) > 64
    assert svc._normalize_runtime_channel(channel) == channel
    paths = svc._resolve_runtime_paths(channel)
    assert str(paths["runtime_status"]).endswith(f"{channel}.json")
    assert str(paths["last"]).endswith(f"{channel}.json")


def test_production_aligned_replay_account_snapshot_root_accepts_accounting_dir(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    accounting_root = tmp_path / "sandbox" / "accounting"
    hist_dir = accounting_root / "account_snapshot_history"
    hist_dir.mkdir(parents=True)
    day = "2026-01-05"
    (hist_dir / f"{day}_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 76000.0,
                "current_portfolio_value": 98000.0,
                "peak_portfolio_value": 100000.0,
                "day_start_portfolio_value": 97500.0,
                "intraday_peak_portfolio_value": 98500.0,
                "positions": {"000001.SZ": {"shares": 800.0, "cost_price": 10.0}},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    account_config = svc.build_historical_account_config_for_replay_day(
        as_of_date=day,
        account_snapshot_root=accounting_root,
    )

    assert isinstance(account_config, dict)
    assert account_config["available_cash"] == 76000.0
    positions = _require_json_dict(account_config["positions"])
    assert _require_json_dict(positions["000001.SZ"])["shares"] == 800.0
    assert account_config["research_only"] is True
    identity = _require_json_dict(account_config["research_account_identity"])
    assert identity["research_only"] is True
    assert identity["lane_id"] == "R"
    snapshot_ref = _require_json_dict(account_config["account_snapshot"])
    assert snapshot_ref["path"].endswith(f"{day}_account_snapshot.json")


def test_replay_account_config_projects_named_seat_cash_maps(
    tmp_path: Path,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    accounting_root = tmp_path / "research_account"
    hist_dir = accounting_root / "account_snapshot_history"
    hist_dir.mkdir(parents=True)
    day = "2026-01-05"
    (hist_dir / f"{day}_account_snapshot.json").write_text(
        json.dumps(
            {
                "as_of_date": day,
                "timezone": "Asia/Shanghai",
                "status": "ok",
                "cash": 200000.0,
                "current_portfolio_value": 200000.0,
                "positions": {},
                "seats": {
                    "stable": {"cash": 50000.0, "positions": {}},
                },
                "seat_cash_by_id": {"stable": 50000.0},
                "seat_reserved_cash_by_id": {"stable": 5000.0},
                "seat_deployable_cash_by_id": {"stable": 45000.0},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    account_config = svc.build_historical_account_config_for_replay_day(
        as_of_date=day,
        account_snapshot_root=accounting_root,
    )

    assert isinstance(account_config, dict)
    stable = _require_json_dict(_require_json_dict(account_config["seats"])["stable"])
    assert stable["cash"] == 50000.0
    assert stable["reserved_cash"] == 5000.0
    assert stable["deployable_cash"] == 45000.0


def test_production_aligned_replay_request_fingerprint_includes_account_snapshot_root() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request_base = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["default", "stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "plan_root": "reports/trader_plans",
        "snapshot_root": "runtime_data/stock_selection_history",
        "generated_plan_root_base": "runtime_data/production_aligned_replay_generated_plans",
    }

    fp_formal = svc.build_request_fingerprint(
        request_payload={
            **request_base,
            "account_snapshot_root": "",
        },
        current_incumbents_snapshot=None,
    )
    fp_research = svc.build_request_fingerprint(
        request_payload={
            **request_base,
            "account_snapshot_root": "runtime_data/research_accounts/demo",
        },
        current_incumbents_snapshot=None,
    )

    assert fp_formal != fp_research


def test_production_aligned_replay_request_fingerprint_includes_frozen_input_content() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request_base = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "plan_root": "reports/trader_plans",
        "snapshot_root": "runtime_data/research_current_selector_snapshots/demo",
        "account_snapshot_root": "runtime_data/research_accounts/demo",
        "generated_plan_root_base": "runtime_data/production_aligned_replay_generated_plans",
        "selector_snapshot_content_digest": "snapshot-v1",
        "account_seed_content_digest": "account-v1",
    }

    baseline = svc.build_request_fingerprint(
        request_payload=request_base,
        current_incumbents_snapshot=None,
    )
    changed_selector = svc.build_request_fingerprint(
        request_payload={**request_base, "selector_snapshot_content_digest": "snapshot-v2"},
        current_incumbents_snapshot=None,
    )
    changed_account = svc.build_request_fingerprint(
        request_payload={**request_base, "account_seed_content_digest": "account-v2"},
        current_incumbents_snapshot=None,
    )

    assert baseline != changed_selector
    assert baseline != changed_account


def test_production_aligned_replay_request_fingerprint_includes_selection_identity() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request_base = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "snapshot_root": "runtime_data/research_current_selector_snapshots/demo",
    }
    identity_a = {
        "candidate_snapshot_kind": "selector_snapshot",
        "candidate_snapshot_as_of_date": "2026-01-05",
        "broad_symbols_hash": "broad-a",
        "fine_symbols_hash": "fine-a",
        "observation_schema_version": "obs-v1",
    }
    identity_b = {**identity_a, "fine_symbols_hash": "fine-b"}

    baseline = svc.build_request_fingerprint(
        request_payload={**request_base, "selection_identity": identity_a},
        current_incumbents_snapshot=None,
    )
    same_identity = svc.build_request_fingerprint(
        request_payload={**request_base, "selection_identity": dict(identity_a)},
        current_incumbents_snapshot=None,
    )
    changed_identity = svc.build_request_fingerprint(
        request_payload={**request_base, "selection_identity": identity_b},
        current_incumbents_snapshot=None,
    )

    assert baseline == same_identity
    assert baseline != changed_identity


def test_production_aligned_replay_request_contract_preserves_selection_identity(
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    selection_identity = {
        "candidate_snapshot_kind": "selector_snapshot",
        "broad_symbols_hash": "broad-a",
        "fine_symbols_hash": "fine-a",
    }
    request = svc.ProductionAlignedReplayRequest(
        start_date="2026-01-05",
        end_date="2026-01-05",
        selection_identity=selection_identity,
    )
    captured: dict[str, object] = {}

    def _capture_request(value: object) -> dict[str, object]:
        captured["request"] = value
        return {"status": "ok"}

    monkeypatch.setattr(svc, "run_production_aligned_replay", _capture_request)
    result = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-05",
        selection_identity=selection_identity,
    )

    assert svc.asdict(request)["selection_identity"] == selection_identity
    captured_request = captured["request"]
    assert isinstance(captured_request, svc.ProductionAlignedReplayRequest)
    assert captured_request.selection_identity == selection_identity
    assert result == {"status": "ok"}


def test_production_aligned_replay_request_fingerprint_includes_artifact_content() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
    }
    incumbents = {
        "stock_selector": {
            "version_id": "selector-v1",
            "manifest_path": "selector.json",
            "manifest_content_identity": {"content_digest": "selector-manifest-a"},
            "model_content_identities_by_trader": {
                "stable": {"content_digest": "selector-model-a"}
            },
        },
        "rl_incumbents": {
            "by_trader": {
                "stable": {
                    "artifact_id": "rl-stable-v1",
                    "manifest_path": "rl.json",
                    "manifest_content_identity": {"content_digest": "rl-manifest-a"},
                    "model_content_identity": {"content_digest": "rl-model-a"},
                    "metadata_content_identity": {"content_digest": "rl-metadata-a"},
                    "signature_digest": "rl-signature-a",
                }
            }
        },
    }

    baseline = svc.build_request_fingerprint(
        request_payload=request,
        current_incumbents_snapshot=incumbents,
    )
    changed_selector = json.loads(json.dumps(incumbents))
    changed_selector["stock_selector"]["model_content_identities_by_trader"][
        "stable"
    ]["content_digest"] = "selector-model-b"
    changed_rl = json.loads(json.dumps(incumbents))
    changed_rl["rl_incumbents"]["by_trader"]["stable"][
        "model_content_identity"
    ]["content_digest"] = "rl-model-b"

    assert baseline != svc.build_request_fingerprint(
        request_payload=request,
        current_incumbents_snapshot=changed_selector,
    )
    assert baseline != svc.build_request_fingerprint(
        request_payload=request,
        current_incumbents_snapshot=changed_rl,
    )


def test_production_aligned_replay_request_fingerprint_includes_account_and_seat_ordering() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request_base = {
        "start_date": "2026-01-05",
        "end_date": "2026-01-05",
        "trader_types": ["stable"],
        "horizons": [25],
        "replay_mode": "rebuild_all_with_current_incumbents",
        "window_sampling": "latest_only",
        "plan_root": "reports/trader_plans",
        "snapshot_root": "runtime_data/stock_selection_history",
        "account_snapshot_root": "runtime_data/research_accounts/demo",
        "generated_plan_root_base": "runtime_data/production_aligned_replay_generated_plans",
    }

    old_ordering = svc.build_request_fingerprint(
        request_payload={**request_base, "account_event_ordering_semantics": "event_id_lexical_v0"},
        current_incumbents_snapshot=None,
    )
    stable_ledger_ordering = svc.build_request_fingerprint(
        request_payload={
            **request_base,
            "account_event_ordering_semantics": "event_time_stable_ledger_order_v1",
        },
        current_incumbents_snapshot=None,
    )

    assert old_ordering != stable_ledger_ordering

    old_seat_ordering = svc.build_request_fingerprint(
        request_payload={
            **request_base,
            "seat_position_ordering_semantics": "global_snapshot_insertion_order_v0",
        },
        current_incumbents_snapshot=None,
    )
    stable_seat_ordering = svc.build_request_fingerprint(
        request_payload={
            **request_base,
            "seat_position_ordering_semantics": "earliest_open_lot_date_then_symbol_v1",
        },
        current_incumbents_snapshot=None,
    )

    assert old_seat_ordering != stable_seat_ordering


def test_replay_fingerprint_changes_when_account_valuation_contract_changes(monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    request = {
        "start_date": "2026-08-24", "end_date": "2026-09-29",
        "replay_mode": "rebuild_all_with_current_incumbents",
        "trader_types": ["trend"], "horizons": [25],
    }
    current = svc.build_request_fingerprint(
        request_payload=request, current_incumbents_snapshot=None,
    )
    monkeypatch.setattr(svc, "ACCOUNT_VALUATION_SEMANTICS", "legacy_next_day_close")
    previous = svc.build_request_fingerprint(
        request_payload=request, current_incumbents_snapshot=None,
    )
    assert current != previous
    # A request cannot opt back into the retired valuation implementation.
    monkeypatch.setattr(svc, "ACCOUNT_VALUATION_SEMANTICS", "local_close_as_of_date_inclusive_v1")
    assert current == svc.build_request_fingerprint(
        request_payload={**request, "account_valuation_semantics": "legacy_next_day_close"},
        current_incumbents_snapshot=None,
    )


def test_production_aligned_replay_resume_reuses_previous_window_result(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_replay_plan_file(plan_root, day, "default")
        _write_replay_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(
        svc,
        "_load_resume_items",
        lambda **kwargs: {
            "2026-01-06": {
                "window_end": "2026-01-06",
                "status": "ok",
                "summary": "resumed",
                "artifacts": {"history": "runtime_data/demo.json"},
            }
        },
    )
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    called = {"eval": 0}

    def _fake_eval(**kwargs):
        called["eval"] += 1
        return {"status": "ok", "summary": "should_not_run", "artifacts": {}}

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
    )

    replay = _require_json_dict(_require_json_dict(report["results"])["offline_eval_replay"])
    assert report["status"] == "ok"
    assert replay["resume_hits"] == 1
    assert called["eval"] == 0
    assert _require_json_rows(replay["items"])[0]["resumed"] is True


def test_production_aligned_replay_writes_replay_profit_diagnostics_when_reports_enabled(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_replay_plan_file(plan_root, day, "default")
        _write_replay_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {
            "status": "ok",
            "summary": "ok",
            "artifacts": {"history": "runtime_data/demo_offline_eval.json"},
            "window_end": kwargs.get("window_end"),
        },
    )
    monkeypatch.setattr(svc, "_refresh_derived_reports", lambda: {"status": "ok"})
    diag_calls: list[dict] = []

    def _fake_profit_path_diagnostics(**kwargs):
        diag_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "artifacts": {
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json"
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        _fake_profit_path_diagnostics,
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=True,
        refresh_derived=False,
    )

    assert report["status"] == "ok"
    assert diag_calls
    assert diag_calls[-1]["scene_type"] == "production_aligned_replay"
    assert diag_calls[-1]["scene_path"] == tmp_path / "runtime" / "last.json"
    assert diag_calls[-1]["write_global_last"] is True


def test_production_aligned_replay_research_channel_keeps_profit_diagnostics_off_global_last(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_replay_plan_file(plan_root, day, "default")
        _write_replay_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "status.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")
    eval_calls: list[dict[str, Any]] = []

    def _fake_eval(**kwargs: Any) -> dict[str, object]:
        eval_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "summary": "ok",
            "artifacts": {"history": "runtime_data/demo_offline_eval.json"},
            "window_end": kwargs.get("window_end"),
        }

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)

    diag_calls: list[dict] = []

    def _fake_profit_path_diagnostics(**kwargs):
        diag_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "artifacts": {
                "scene_last_path": "runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json",
                "global_last_written": False,
            },
        }

    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        _fake_profit_path_diagnostics,
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=True,
        refresh_derived=False,
        runtime_channel="research_step_c_selection_scores_raw",
    )

    assert report["status"] == "ok"
    assert eval_calls[-1]["write_history"] is False
    assert diag_calls
    assert diag_calls[-1]["scene_type"] == "production_aligned_replay"
    assert diag_calls[-1]["write_global_last"] is False
    replay = _require_json_dict(_require_json_dict(report["results"])["offline_eval_replay"])
    item = _require_json_dict(_require_json_rows(replay["items"])[0])
    snapshot = Path(str(_require_json_dict(item["artifacts"])["research_snapshot"]))
    assert snapshot.exists()
    assert _require_json_dict(json.loads(snapshot.read_text(encoding="utf-8")))["summary"] == "ok"


def test_production_aligned_replay_research_channel_cannot_refresh_official_latest(
    tmp_path: Path,
    monkeypatch,
) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_replay_plan_file(plan_root, day, "default")
        _write_replay_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "history")

    eval_calls: list[dict[str, Any]] = []

    def _fake_eval(**kwargs):
        eval_calls.append(dict(kwargs))
        return {
            "status": "ok",
            "summary": "ok",
            "artifacts": {},
            "window_end": kwargs.get("window_end"),
        }

    monkeypatch.setattr(svc, "generate_trading_plan_offline_evaluation_report", _fake_eval)
    refresh_calls = {"count": 0}

    def _fake_refresh_derived_reports():
        refresh_calls["count"] += 1
        return {"status": "ok"}

    monkeypatch.setattr(
        svc,
        "_refresh_derived_reports",
        _fake_refresh_derived_reports,
    )
    monkeypatch.setattr(
        "zservices.preflight.profit_path_diagnostics_service.generate_profit_path_diagnostics",
        lambda **kwargs: {"status": "ok", "artifacts": {"scene_last_path": "runtime_data/demo.json"}},
    )

    with pytest.raises(TypeError, match="unexpected replay request argument: write_last"):
        svc.generate_production_aligned_replay_report(
            start_date="2026-01-05",
            end_date="2026-01-06",
            trader_types=["default", "stable"],
            plan_root=str(plan_root),
            write_reports=True,
            write_last=True,
            refresh_derived=True,
            runtime_channel="research_guard_demo",
        )

    assert not eval_calls
    assert refresh_calls["count"] == 0


def test_production_aligned_replay_research_channel_uses_isolated_runtime_paths(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    plan_root = tmp_path / "plans"
    for day in ["2026-01-05", "2026-01-06"]:
        _write_replay_plan_file(plan_root, day, "default")
        _write_replay_plan_file(plan_root, day, "stable")

    class _Calendar:
        def get_trading_days(self, *, start_date: str, end_date: str):
            _ = (start_date, end_date)
            return SimpleNamespace(trading_days=["2026-01-05", "2026-01-06"], error_message=None)

    monkeypatch.setattr(svc, "get_calendar_service", lambda: _Calendar())
    monkeypatch.setattr(svc, "LOCK_PATH", tmp_path / "locks" / "production_aligned_replay.lock")
    monkeypatch.setattr(svc, "RUNTIME_STATUS_PATH", tmp_path / "runtime" / "production_aligned_replay_runtime.json")
    monkeypatch.setattr(svc, "OUT_LAST", tmp_path / "runtime" / "production_aligned_replay_last.json")
    monkeypatch.setattr(svc, "OUT_HIST_DIR", tmp_path / "runtime" / "production_aligned_replay_history")
    monkeypatch.setattr(
        svc,
        "generate_trading_plan_offline_evaluation_report",
        lambda **kwargs: {"status": "ok", "summary": "ok", "artifacts": {}, "window_end": kwargs.get("window_end")},
    )

    report = svc.generate_production_aligned_replay_report(
        start_date="2026-01-05",
        end_date="2026-01-06",
        trader_types=["default", "stable"],
        plan_root=str(plan_root),
        write_reports=False,
        runtime_channel="research_demo",
        trace_id="trace-demo",
        parent_trace_id="parent-demo",
    )

    assert report["status"] == "ok"
    assert report["runtime_channel"] == "research_demo"
    assert report["trace_id"] == "trace-demo"
    assert report["parent_trace_id"] == "parent-demo"
    artifacts = _require_json_dict(report["artifacts"])
    assert str(artifacts["runtime_status"]).endswith("production_aligned_replay_runtime__research_demo.json")
    assert str(artifacts["lock_path"]).endswith("production_aligned_replay__research_demo.lock")

    runtime_state = json.loads(
        (tmp_path / "runtime" / "production_aligned_replay_runtime__research_demo.json").read_text(encoding="utf-8")
    )
    assert runtime_state["runtime_channel"] == "research_demo"
    assert runtime_state["trace_id"] == "trace-demo"
    assert runtime_state["parent_trace_id"] == "parent-demo"


def test_production_aligned_replay_report_writes_content_identity(tmp_path: Path, monkeypatch) -> None:
    import zservices.trading.production_aligned_replay_service as svc

    out_last = tmp_path / "runtime" / "last.json"
    history_dir = tmp_path / "runtime" / "history"
    monkeypatch.setattr(
        svc,
        "_resolve_runtime_paths",
        lambda _channel: {
            "last": out_last,
            "history_dir": history_dir,
        },
    )

    request = svc.ProductionAlignedReplayRequest(
        start_date="2026-01-05",
        end_date="2026-01-06",
        runtime_channel="research_demo",
        write_reports=True,
    )
    report: dict[str, object] = {
        "run_id": "production_aligned_replay_test",
        "request_fingerprint": "fingerprint-test",
        "runtime_channel": "research_demo",
        "generated_at": "2026-01-06T00:00:00+00:00",
        "artifacts": {},
    }

    svc._write_report_artifacts(report=report, request=request)

    identity = report["artifacts"]["report_content_identity"]
    assert identity["identity_scope"] == "production_aligned_replay_report_content_sha256_v1"
    assert identity["report_revision"] == svc.PRODUCTION_ALIGNED_REPLAY_REPORT_REVISION
    assert identity["facts_only"] is True
    provenance = report["report_provenance"]
    assert provenance["schema_version"] == "replay_report_provenance_v1"
    assert provenance["content_identity"] == identity
    assert provenance["status"] == "incomplete"
    digest_payload = dict(report)
    digest_payload.pop("report_provenance")
    digest_artifacts = dict(report["artifacts"])
    digest_artifacts.pop("report_content_identity")
    digest_payload["artifacts"] = digest_artifacts
    assert identity["content_digest"] == svc._canonical_payload_digest(digest_payload)

    last_path = out_last
    history_path = history_dir / "2026-01-06_fingerprint-test_production_aligned_replay_test.json"
    assert json.loads(last_path.read_text(encoding="utf-8"))["artifacts"]["report_content_identity"] == identity
    assert json.loads(history_path.read_text(encoding="utf-8"))["artifacts"]["report_content_identity"] == identity


def test_build_plan_inputs_for_snapshot_includes_research_flags_only_when_provided() -> None:
    import zservices.trading.production_aligned_replay_service as svc

    snapshot_path = Path("runtime_data/stock_selection_history/2026-01-07_stock_selection_by_trader.json")
    baseline = svc.build_plan_inputs_for_snapshot(snapshot_path, ["opportunistic"])
    assert "research_experiment_flags" not in baseline["opportunistic"]

    flagged = svc.build_plan_inputs_for_snapshot(
        snapshot_path,
        ["opportunistic"],
        research_experiment_flags={"opportunistic_research_candidate_a": True},
    )
    assert flagged["opportunistic"]["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }
    assert flagged["default"]["research_experiment_flags"] == {
        "opportunistic_research_candidate_a": True
    }
