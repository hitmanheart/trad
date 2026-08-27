"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_request_service.py
文件名：test_ai_trading_decision_request_service.py
主要功能/职责：验证 AI 组合决策 P0 compact request 的时钟、身份、RAW 完整性与泄漏边界。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from pathlib import Path

from zservices.preflight.ai_trading_decision_request_service import (
    build_ai_trading_decision_account_input,
    build_ai_trading_decision_request,
    validate_ai_model_input_allowlist,
)

JsonDict = dict[str, object]
TRADERS = ("stable", "trend", "opportunistic", "explorer")


class _Calendar:
    def get_trading_dates(
        self,
        start_date: str,
        end_date: str,
        source: object | None = None,
        force_refresh: bool = False,
    ) -> list[str]:
        _ = (start_date, end_date, source, force_refresh)
        return ["2026-08-27", "2026-08-28"]


class _AccountValidator:
    def validate_snapshot_provenance(
        self,
        *,
        snapshot: Mapping[str, object],
        as_of_date: str,
        require_provenance: bool = False,
    ) -> str | None:
        _ = (snapshot, as_of_date, require_provenance)
        return None


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _content_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _dict(value: object) -> dict[str, object]:
    assert isinstance(value, Mapping)
    return dict(value)


def _list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


def _build_fixture(root: Path, *, include_complete_raw: bool = True) -> JsonDict:
    as_of_date = "2026-08-26"
    selector_by_trader: JsonDict = {}
    incumbents: JsonDict = {}
    plan_diag_by_trader: JsonDict = {}
    seats: JsonDict = {}
    for index, trader in enumerate(TRADERS):
        symbol = f"00000{index + 1}.SZ"
        selector_model = root / "models" / "stock_selection_lgbm_ranker" / f"{trader}.pkl"
        selector_model.parent.mkdir(parents=True, exist_ok=True)
        selector_model.write_bytes(f"selector-{trader}".encode())
        selector_by_trader[trader] = {
            "selected_symbols": [symbol],
            "scores": [0.9 - index * 0.1],
            "stock_selector_version_id": "selector-v1",
            "feature_scope_signature": f"scope-{trader}",
            "diagnostics": {
                "model_path": selector_model.relative_to(root).as_posix(),
                "label_version": f"label-{trader}",
            },
        }

        artifact_id = f"rl-{trader}-v1"
        run_id = f"run-{trader}-v1"
        manifest = root / "runtime_data" / "training_runs" / run_id / "manifest.json"
        _write_json(
            manifest,
            {
                "status": "completed",
                "trader_type": trader,
                "metadata": {
                    "trader_style_profile": {
                        "facts_only": True,
                        "trader_type": trader,
                        "style_goal": f"{trader}-style",
                        "turnover_bias": "medium",
                        "exploration_bias": "low",
                        "buy_step_ratio": 0.1,
                        "continue_stage1_scale": 0.3,
                        "continue_stage2_scale": 1.0,
                        "stage1_pool_strategy": "broad_universe_shared",
                        "stage2_pool_strategy": "candidate_order_prefix_then_seeded_backfill",
                    }
                },
            },
        )
        model = root / "models" / "models" / f"{artifact_id}.zip"
        model.parent.mkdir(parents=True, exist_ok=True)
        model.write_bytes(f"model-{trader}".encode())
        metadata = root / "models" / "metadata" / f"{artifact_id}.json"
        _write_json(metadata, {"artifact_id": artifact_id})
        incumbents[trader] = {
            "artifact_id": artifact_id,
            "run_id": run_id,
            "manifest_path": manifest.relative_to(root).as_posix(),
            "signature_digest": f"signature-{trader}",
        }
        serving: JsonDict = {
            "active_symbols": [symbol],
            "artifact_id": artifact_id,
            "rl_artifact_id": artifact_id,
        }
        if include_complete_raw:
            serving["policy_raw_target_rows_status"] = "complete_serving_rows"
            serving["policy_raw_target_rows"] = [
                {
                    "symbol": symbol,
                    "slot_index": index,
                    "rl_target_position_seat_local": 0.2,
                    "rl_current_position_seat_local": 0.1,
                    "seat_to_account_position_scale": 0.25,
                    "action_hint": "increase",
                    "confidence": 0.7,
                    "effective_selection_score": 0.8,
                    "has_position": False,
                    "formal_target": 0.99,
                    "team_gate": {"allowed": True},
                }
            ]
        plan_diag_by_trader[trader] = {"rl_serving_summary": serving}
        positions: JsonDict = {}
        if trader == "stable":
            positions["600000.SH"] = {
                "shares_total": 100.0,
                "sellable_shares": 100.0,
                "locked_shares_today": 0.0,
                "avg_cost": 10.0,
                "last_price": 10.5,
                "market_value": 1050.0,
            }
        seats[trader] = {"cash": 50000.0, "positions": positions}

    selector_manifest = root / "runtime_data" / "stock_selection_lgbm_ranker" / "manifest.json"
    _write_json(selector_manifest, {"status": "completed", "traders": list(TRADERS)})
    selector = {
        "as_of_date": as_of_date,
        "snapshot_schema_version": "v2",
        "candidate_generation_version_id": "candidate-v1",
        "stock_selector_manifest_path": selector_manifest.relative_to(root).as_posix(),
        "stock_selection_by_trader": selector_by_trader,
    }
    selector_path = (
        root
        / "runtime_data"
        / "stock_selection_history"
        / f"{as_of_date}_stock_selection_by_trader.json"
    )
    _write_json(selector_path, selector)

    plan = {
        "plan_metadata": {
            "as_of_date": as_of_date,
            "generated_at": "2026-08-26T19:50:56+08:00",
            "plan_type": "official",
            "cost_model": {
                "model_id": "cn_a_stock_v0",
                "commission": 0.00012,
                "slippage": 0.0002,
                "transaction_cost_rate": 0.00032,
            },
            "rl_runtime": {
                "incumbent_identity_contract_version": "rl_incumbent_identity_v1",
                "incumbents_by_trader": incumbents,
            },
        },
        "trading_plan": {"orders": [{"symbol": "LEAK.SZ"}]},
        "signals": [{"symbol": "LEAK.SZ", "target_position": 1.0}],
        "diagnostics": {
            "market_env": {
                "as_of_date": as_of_date,
                "index_symbol": "000001.SH",
                "probability_direction_top1": "neutral",
                "probability_direction_confidence": 0.55,
                "probability_direction_top2_margin": 0.15,
                "probability_volatility_top1": "high_volatility",
                "probability_volatility_confidence": 0.65,
                "probability_volatility_top2_margin": 0.20,
                "probability_combined_state": "neutral+high_volatility",
                "probability_combined_confidence": 0.55,
                "probability_combined_margin": 0.15,
                "probability_axis_uncertain": False,
                "volatility_state": "medium",
                "trend_direction": "downward",
                "trend_strength": 0.2,
                "model_version": "market-env-v1",
                "cache_diag": {"pointer_generated_at": "2026-08-26T19:15:03+08:00"},
                "suggested_cap_factor": 0.5,
            },
            "per_trader": plan_diag_by_trader,
        },
        "cloud_review_payload": {"ignored_large_text": "x" * 100_000},
    }
    formal_plan_path = (
        root / "reports" / "trader_plans" / as_of_date / "trading_plan_final.json"
    )
    _write_json(formal_plan_path, plan)

    account = {
        "as_of_date": as_of_date,
        "status": "ok",
        "epoch_id": "account-v1",
        "source_event_count": 4,
        "source_events_sha256": "events-digest-v1",
        "seats": seats,
    }
    account_root = root / "runtime_data" / "research_accounts" / "ai_decision_A"
    account_path = (
        account_root
        / "account_snapshot_history"
        / f"{as_of_date}_account_snapshot.json"
    )
    account["evidence"] = {
        "research_only": True,
        "lane_id": "A",
        "seed_state_digest": "seed-digest-a",
    }
    _write_json(account_path, account)
    _write_json(
        account_root / "account_epoch.json",
        {
            "epoch_id": "account-v1",
            "research_only": True,
            "lane_id": "A",
            "seed_state_digest": "seed-digest-a",
        },
    )
    seat_inputs: JsonDict = {}
    for trader in TRADERS:
        seat = _dict(seats[trader])
        projected_positions: list[object] = []
        positions = _dict(seat.get("positions"))
        for symbol, position in sorted(positions.items()):
            projected_positions.append({"symbol": symbol, **_dict(position)})
        seat_inputs[trader] = {
            "cash": float(seat["cash"]),
            "positions": projected_positions,
        }
    raw_plan = json.loads(json.dumps(plan, ensure_ascii=False))
    raw_plan["track_id"] = "A"
    raw_plan["research_only"] = True
    raw_plan["plan_metadata"]["plan_type"] = "research"
    raw_plan["plan_metadata"]["decision_cutoff"] = "2026-08-26T19:50:56+08:00"
    raw_plan["account_identity"] = {
        "track_id": "A",
        "lane_id": "A",
        "epoch_id": "account-v1",
        "seed_state_digest": "seed-digest-a",
        "snapshot_content_digest": hashlib.sha256(account_path.read_bytes()).hexdigest(),
        "seat_state_content_digest": _content_digest(seat_inputs),
    }
    raw_plan_path = (
        root
        / "runtime_data"
        / "research"
        / "ai_trading_decision"
        / "raw_plans"
        / f"{as_of_date}_a_track_raw.json"
    )
    _write_json(raw_plan_path, raw_plan)

    breadth = {
        "schema_version": "market_breadth_daily_v1",
        "status": "ready",
        "generated_at_utc": "2026-08-26T19:43:13+08:00",
        "as_of_date": as_of_date,
        "breadth": 0.53,
        "down_breadth": 0.44,
        "net_breadth": 0.09,
        "breadth_3d_avg": 0.52,
        "breadth_5d_avg": 0.55,
        "breadth_3d_trend": 0.01,
        "breadth_5d_trend": -0.02,
        "health_state": "neutral",
        "market_state_crosscheck": {
            "signal": "DIVERGENT",
            "risk_note": "three_sources_diverge",
            "index_direction": "down",
            "sector_direction": "up",
            "stock_direction": "flat",
            "sector_breadth_ratio": 0.70,
        },
    }
    breadth_path = (
        root
        / "runtime_data"
        / "market_breadth_daily_history"
        / f"{as_of_date}_fixture_market_breadth_daily.json"
    )
    _write_json(breadth_path, breadth)

    return {
        "as_of_date": as_of_date,
        "formal_plan_path": formal_plan_path,
        "raw_plan_path": raw_plan_path,
        "account_root": account_root,
        "account_path": account_path,
    }


def _build_request(root: Path, fixture: Mapping[str, object]) -> JsonDict:
    return build_ai_trading_decision_request(
        as_of_date=str(fixture["as_of_date"]),
        project_root=root,
        formal_plan_path=Path(str(fixture["formal_plan_path"])),
        raw_plan_path=Path(str(fixture["raw_plan_path"])),
        a_track_account_root=Path(str(fixture["account_root"])),
        a_track_account_snapshot_path=Path(str(fixture["account_path"])),
        calendar_service=_Calendar(),
        account_snapshot_validator=_AccountValidator(),
    )


def test_public_account_input_reuses_compact_request_identity_rules(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)

    account_inputs, account_identity, blockers = build_ai_trading_decision_account_input(
        project_root=tmp_path,
        a_track_account_root=Path(str(fixture["account_root"])),
        a_track_account_snapshot_path=Path(str(fixture["account_path"])),
        as_of_date=str(fixture["as_of_date"]),
        account_snapshot_validator=_AccountValidator(),
    )
    request = _build_request(tmp_path, fixture)

    assert blockers == []
    assert account_identity == _dict(_dict(request["upstream_identity_refs"])["account_state"])
    trader_inputs = _dict(request["model_input"])["traders"]
    assert isinstance(trader_inputs, Mapping)
    assert account_inputs == {
        trader: _dict(_dict(trader_inputs[trader])["account"])
        for trader in TRADERS
    }


def test_public_account_input_fails_closed_for_missing_snapshot(tmp_path: Path) -> None:
    account_inputs, account_identity, blockers = build_ai_trading_decision_account_input(
        project_root=tmp_path,
        a_track_account_root=tmp_path / "research" / "A",
        a_track_account_snapshot_path=tmp_path / "research" / "A" / "missing.json",
        as_of_date="2026-08-26",
        account_snapshot_validator=_AccountValidator(),
    )

    assert account_inputs == {}
    assert account_identity == {}
    assert blockers == ["a_track_account_snapshot_missing_or_invalid"]


def test_compact_request_ready_is_deterministic_and_excludes_formal_answers(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)

    first = _build_request(tmp_path, fixture)
    second = _build_request(tmp_path, fixture)

    assert first["status"] == "ready"
    assert first["write_performed"] is False
    assert first["ai_input_fingerprint"] == second["ai_input_fingerprint"]
    assert first["decision_clock"] == {
        "status": "ready",
        "as_of_date": "2026-08-26",
        "decision_cutoff": "2026-08-26T19:50:56+08:00",
        "execution_date": "2026-08-27",
        "timezone_semantics": "explicit_offset_from_formal_plan_generated_at",
        "blockers": [],
    }
    model_input = first["model_input"]
    assert isinstance(model_input, dict)
    serialized = json.dumps(model_input, ensure_ascii=False, sort_keys=True)
    assert "LEAK.SZ" not in serialized
    assert "formal_target" not in serialized
    assert "team_gate" not in serialized
    assert "orders" not in serialized
    traders = model_input["traders"]
    assert isinstance(traders, dict)
    stable = traders["stable"]
    assert isinstance(stable, dict)
    assert stable["eligible_symbols"] == ["000001.SZ", "600000.SH"]
    style_profile = _dict(stable["style_profile"])
    assert style_profile["trader_type"] == "stable"
    assert style_profile["style_goal"] == "stable-style"
    for trader in TRADERS:
        assert _dict(_dict(traders[trader])["style_profile"])["trader_type"] == trader
    assert model_input["evidence_gaps"] == [
        "external_evidence_missing",
        "funding_evidence_missing",
        "sector_evidence_missing",
        "stock_behavior_evidence_missing",
    ]
    assert first["leakage_guard"] == {
        "status": "passed",
        "allowlist_version": "ai_trading_decision_model_input_allowlist_v3",
        "forbidden_paths": [],
    }
    warnings = _list(_dict(first["preflight"])["warnings"])
    assert warnings == model_input["evidence_gaps"]
    compact_size = len(json.dumps(first, ensure_ascii=False, separators=(",", ":")).encode())
    plan_size = Path(str(fixture["formal_plan_path"])).stat().st_size
    assert compact_size <= plan_size * 0.4


def test_compact_request_fingerprint_changes_when_raw_target_changes(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    plan_path = Path(str(fixture["raw_plan_path"]))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    raw_rows = plan["diagnostics"]["per_trader"]["stable"]["rl_serving_summary"][
        "policy_raw_target_rows"
    ]
    raw_rows[0]["rl_target_position_seat_local"] = 0.3
    _write_json(plan_path, plan)

    after = _build_request(tmp_path, fixture)

    assert before["status"] == after["status"] == "ready"
    assert before["ai_input_fingerprint"] != after["ai_input_fingerprint"]


def test_compact_request_ignores_formal_raw_rows(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    formal_path = Path(str(fixture["formal_plan_path"]))
    formal = json.loads(formal_path.read_text(encoding="utf-8"))
    formal["diagnostics"]["per_trader"]["stable"]["rl_serving_summary"][
        "policy_raw_target_rows"
    ][0]["rl_target_position_seat_local"] = 0.99
    _write_json(formal_path, formal)

    after = _build_request(tmp_path, fixture)

    assert before["status"] == after["status"] == "ready"
    assert before["ai_input_fingerprint"] == after["ai_input_fingerprint"]


def test_compact_request_requires_explicit_a_track_account(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)

    result = build_ai_trading_decision_request(
        as_of_date=str(fixture["as_of_date"]),
        project_root=tmp_path,
        formal_plan_path=Path(str(fixture["formal_plan_path"])),
        raw_plan_path=Path(str(fixture["raw_plan_path"])),
        calendar_service=_Calendar(),
        account_snapshot_validator=_AccountValidator(),
    )

    assert result["status"] == "unavailable"
    blockers = _list(_dict(result["preflight"])["blockers"])
    assert "a_track_account_root_missing" in blockers
    assert "a_track_account_snapshot_missing_or_invalid" in blockers


def test_compact_request_rejects_formal_account_root(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    formal_account_root = tmp_path / "runtime_data" / "accounting"
    formal_account_path = (
        formal_account_root
        / "account_snapshot_history"
        / "2026-08-26_account_snapshot.json"
    )
    account_payload = json.loads(
        Path(str(fixture["account_path"])).read_text(encoding="utf-8")
    )
    epoch_payload = json.loads(
        (Path(str(fixture["account_root"])) / "account_epoch.json").read_text(
            encoding="utf-8"
        )
    )
    _write_json(formal_account_path, account_payload)
    _write_json(formal_account_root / "account_epoch.json", epoch_payload)

    result = build_ai_trading_decision_request(
        as_of_date=str(fixture["as_of_date"]),
        project_root=tmp_path,
        formal_plan_path=Path(str(fixture["formal_plan_path"])),
        raw_plan_path=Path(str(fixture["raw_plan_path"])),
        a_track_account_root=formal_account_root,
        a_track_account_snapshot_path=formal_account_path,
        calendar_service=_Calendar(),
        account_snapshot_validator=_AccountValidator(),
    )

    assert result["status"] == "unavailable"
    blockers = _list(_dict(result["preflight"])["blockers"])
    assert "a_track_formal_account_root_forbidden" in blockers


def test_compact_request_rejects_raw_account_identity_mismatch(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    raw_path = Path(str(fixture["raw_plan_path"]))
    raw = json.loads(raw_path.read_text(encoding="utf-8"))
    raw["account_identity"]["lane_id"] = "F"
    _write_json(raw_path, raw)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    blockers = _list(_dict(result["preflight"])["blockers"])
    assert "a_track_raw_account_identity_mismatch:lane_id" in blockers


def test_compact_request_fails_closed_when_complete_raw_rows_are_absent(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path, include_complete_raw=False)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    assert result["ai_input_fingerprint"] == ""
    assert result["model_input"] == {}
    blockers = _list(_dict(result["preflight"])["blockers"])
    for trader in TRADERS:
        assert f"policy_raw_target_rows_status_invalid:{trader}" in blockers
        assert f"policy_raw_target_rows_incomplete:{trader}" in blockers


def test_compact_request_rejects_selector_date_mismatch(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    selector_path = (
        tmp_path
        / "runtime_data"
        / "stock_selection_history"
        / "2026-08-26_stock_selection_by_trader.json"
    )
    selector = json.loads(selector_path.read_text(encoding="utf-8"))
    selector["as_of_date"] = "2026-08-25"
    _write_json(selector_path, selector)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    blockers = _list(_dict(result["preflight"])["blockers"])
    assert "selector_snapshot_as_of_date_mismatch" in blockers


def test_compact_request_rejects_non_official_plan(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    plan_path = Path(str(fixture["formal_plan_path"]))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    plan["plan_metadata"]["plan_type"] = "governed"
    _write_json(plan_path, plan)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    blockers = _list(_dict(result["preflight"])["blockers"])
    assert "formal_plan_type_not_official" in blockers


def test_positive_allowlist_rejects_unknown_nested_formal_answer() -> None:
    model_input = {
        "decision_context": {},
        "market": {"market_env": {}, "market_breadth": {"crosscheck": {}}},
        "execution_contract": {"cost_model": {}},
        "traders": {
            trader: {
                "selector_topn": [],
                "policy_raw_target_rows": [],
                "account": {"cash": 0.0, "positions": []},
                "eligible_symbols": [],
                "style_profile": {
                    "facts_only": True,
                    "trader_type": trader,
                    "style_goal": f"{trader}-style",
                    "turnover_bias": "medium",
                    "exploration_bias": "low",
                    "buy_step_ratio": 0.1,
                    "continue_stage1_scale": 0.3,
                    "continue_stage2_scale": 1.0,
                    "stage1_pool_strategy": "broad_universe_shared",
                    "stage2_pool_strategy": "candidate_order_prefix_then_seeded_backfill",
                },
            }
            for trader in TRADERS
        },
        "evidence_gaps": [],
    }
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    stable["formal_summary"] = {"target_position": 0.9}
    traders["stable"] = stable
    model_input["traders"] = traders

    violations = validate_ai_model_input_allowlist(model_input)

    assert "model_input.traders.stable.formal_summary" in violations
