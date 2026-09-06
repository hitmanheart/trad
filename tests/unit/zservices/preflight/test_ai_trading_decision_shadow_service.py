"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_shadow_service.py
文件名：test_ai_trading_decision_shadow_service.py
文件职责：验证 Phase 2 R/A 日级编排、不可变计划选择和迟到响应隔离。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from zservices.preflight import ai_trading_decision_shadow_service as svc
from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig

TRADERS = ("stable", "trend", "opportunistic", "explorer")
REQUEST_ID = "req-20260105-abcdef01"


def test_prepare_returns_busy_when_shadow_prepare_lock_is_held(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(svc, "try_acquire_process_lock", lambda *, path: None)
    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=tmp_path / "selector.json",
        seed_account_root=tmp_path / "formal-accounting",
        project_root=tmp_path,
        research_root=tmp_path / "ai_trading" / "test" / "research",
    )
    assert result["status"] == "busy"
    assert result["reason"] == "shadow_prepare_process_lock_busy"
    assert result["lock_path"].endswith(
        "ai_trading/test/research/locks/prepare_ai_trading_decision_shadow.lock"
    )


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def test_historical_prior_day_model_ready_requires_validated_four_seat_artifacts(
    tmp_path: Path,
) -> None:
    research = tmp_path / "ai_trading" / "runtime" / "replay" / "runs" / "replay-1"
    request_id = "atd_" + "a" * 32
    _write_json(
        research / "outbox" / f"{request_id}.json",
        {"compact_request": {"decision_clock": {"as_of_date": "2026-01-05"}}},
    )
    inbox = research / "inbox" / request_id
    _write_json(inbox / "runner_receipt.json", {"status": "success", "historical_replay": True})
    _write_json(inbox / "validator_receipt.json", {"status": "validated"})
    _write_json(inbox / "shadow_finalize_receipt.json", {"status": "materialized"})
    _write_json(
        research / "history" / "2026-01-05" / request_id / "target_portfolio.json",
        {
            "status": "ready",
            "seats": {trader: {"status": "accepted"} for trader in TRADERS},
        },
    )

    assert svc._historical_prior_day_model_ready(
        research_root=research, previous_as_of_date="2026-01-05"
    ) is True

    _write_json(inbox / "shadow_finalize_receipt.json", {"status": "late_after_execution_seal"})
    assert svc._historical_prior_day_model_ready(
        research_root=research, previous_as_of_date="2026-01-05"
    ) is False


def _shadow_plan_payload(
    *,
    trader: str,
    as_of_date: str,
    plan_kind: str,
    request_id: str | None = None,
) -> dict[str, object]:
    seat = trader if trader in TRADERS else "stable"
    shadow: dict[str, object] = {
        "schema_version": svc.AI_SHADOW_PLAN_SCHEMA_VERSION,
        "as_of_date": as_of_date,
        "lane_id": "A",
        "plan_kind": plan_kind,
        "immutable": True,
    }
    if request_id is not None:
        shadow.update(
            {
                "request_id": request_id,
                "ai_input_fingerprint": "a" * 64,
                "policy_version": "policy-v1",
            }
        )
    return {
        "research_only": True,
        "track_id": "A",
        "shadow_plan": shadow,
        "plan_metadata": {
            "as_of_date": as_of_date,
            "decision_cutoff": f"{as_of_date}T15:01:00+08:00",
            "plan_type": "research_shadow",
            "cost_model": {
                "model_id": "cn_a_stock_v0",
                "commission": 0.0001,
                "slippage": 0.0002,
                "transaction_cost_rate": 0.0003,
            },
        },
        "plan_inputs": {
            "default": {
                "portfolio_context": {
                    "seat_state_snapshot": {
                        "seats": {
                            seat: {
                                "owner_trader": seat,
                                "status": "limited",
                                "constraints_applied": ["no_owned_signals_today"],
                                "approved_buying_power": 50000.0,
                                "deployable_cash": 50000.0,
                                "cash": 50000.0,
                                "seat_to_account_position_scale": 0.25,
                                "feature_snapshot": {"total_capital_estimate": 50000.0},
                            }
                        }
                    }
                }
            }
        },
        "signals": [],
        "diagnostics": {},
        "trading_plan": {"status": "no_orders", "orders": []},
    }


def _write_plan_root(
    root: Path,
    *,
    as_of_date: str = "2026-01-05",
    plan_kind: str = "a_fallback",
    request_id: str | None = None,
) -> None:
    for trader in (*TRADERS, "final"):
        _write_json(
            root / f"trading_plan_{trader}.json",
            _shadow_plan_payload(
                trader=trader,
                as_of_date=as_of_date,
                plan_kind=plan_kind,
                request_id=request_id,
            ),
        )


def _project_and_research(tmp_path: Path) -> tuple[Path, Path]:
    project = tmp_path / "project"
    research = project / "ai_trading" / "test" / "ai_trading_decision"
    project.mkdir(parents=True)
    return project, research


def _compact_request() -> dict[str, object]:
    traders: dict[str, object] = {}
    for index, trader in enumerate(TRADERS, start=1):
        symbol = f"00000{index}.SZ"
        traders[trader] = {
            "policy_raw_target_rows": [
                {
                    "symbol": symbol,
                    "rl_target_position_seat_local": 0.10,
                    "rl_current_position_seat_local": 0.0,
                    "seat_to_account_position_scale": 0.25,
                }
            ]
        }
    return {
        "status": "ready",
        "track_id": "A",
        "research_only": True,
        "ai_input_fingerprint": "a" * 64,
        "decision_clock": {
            "as_of_date": "2026-01-05",
            "decision_cutoff": "2026-01-05T15:01:00+08:00",
            "execution_date": "2026-01-06",
        },
        "model_input": {"traders": traders},
    }


def _target_plan() -> dict[str, object]:
    seats: dict[str, object] = {}
    for index, trader in enumerate(TRADERS, start=1):
        seats[trader] = {
            "status": "accepted",
            "decision_source": "ai_trading_decision",
            "targets": [
                {
                    "symbol": f"00000{index}.SZ",
                    "target_position_seat_local": 0.20,
                    "reason_codes": ["raw_timing"],
                    "evidence_refs": [f"/model_input/traders/{trader}/policy_raw_target_rows/0"],
                }
            ],
            "rejection_reasons": [],
        }
    return {
        "schema_version": "ai_research_target_plan_v1",
        "track_id": "A",
        "research_only": True,
        "status": "ready",
        "ai_input_fingerprint": "a" * 64,
        "seats": seats,
    }


def _write_validated_exchange_history(research: Path) -> None:
    compact = _compact_request()
    target = _target_plan()
    _write_json(
        research / "outbox" / f"{REQUEST_ID}.json",
        {
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
            "compact_request": compact,
            "policy": {"policy_version": "policy-v1"},
        },
    )
    history = research / "history" / "2026-01-05" / REQUEST_ID
    _write_json(history / "target_portfolio.json", target)
    _write_json(
        history / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
            "ai_input_fingerprint": "a" * 64,
            "target_portfolio_sha256": svc._content_digest(target),
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID},
    )


def _patch_enabled_policy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        svc,
        "load_ai_trading_decision_policy",
        lambda **_kwargs: {"enabled": True, "policy_version": "policy-v1"},
    )


def test_policy_raw_generation_uses_existing_generation_and_adapter_apis(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    _write_json(selector, {"as_of_date": "2026-01-05"})
    calls: dict[str, object] = {"adapters": []}

    def _build_config(**kwargs: object) -> TradingPlanGenerationConfig:
        calls["config"] = kwargs
        return TradingPlanGenerationConfig()

    def _generate(**kwargs: object) -> None:
        output = Path(str(kwargs["output_dir"]))
        for trader in (*TRADERS, "final"):
            _write_json(
                output / f"trading_plan_{trader}.json",
                {
                    "plan_metadata": {"as_of_date": "2026-01-05"},
                    "diagnostics": {},
                    "plan_inputs": {},
                    "signals": [],
                    "trading_plan": {"orders": []},
                },
            )

    def _adapt(**kwargs: object) -> dict[str, object]:
        adapters = calls["adapters"]
        assert isinstance(adapters, list)
        adapters.append(kwargs["trader_type"])
        return {"status": "ok"}

    monkeypatch.setattr(svc, "build_replay_plan_generation_config", _build_config)
    monkeypatch.setattr(svc, "generate_trading_plan_for_date", _generate)
    monkeypatch.setattr(svc, "adapt_generated_plan_orders_from_policy_raw", _adapt)

    target = research / "plans" / "R" / "2026-01-05"
    result = svc._generate_policy_raw_plan(
        lane_id="R",
        plan_kind="r_policy_raw",
        target_root=target,
        generated_plan_root=research / "plans" / "R",
        as_of_date="2026-01-05",
        decision_cutoff="2026-01-05T15:01:00+08:00",
        selector_snapshot_path=selector,
        account_config={"cash": 200000.0},
        account_identity={"lane_id": "R", "seed_state_digest": "seed"},
        trader_rl_serving_registry_path=None,
        base_generation_config=None,
    )

    assert result["status"] == "published"
    assert calls["adapters"] == list(TRADERS)
    final = json.loads((target / "trading_plan_final.json").read_text(encoding="utf-8"))
    assert final["research_only"] is True
    assert final["track_id"] == "R"
    assert final["shadow_plan"]["plan_kind"] == "r_policy_raw"


def test_formal_market_env_evidence_is_bound_to_the_historical_plan(tmp_path: Path) -> None:
    formal = tmp_path / "formal.json"
    evidence = {
        "status": "success",
        "as_of_date": "2026-01-05",
        "model_version": "market_env_v1",
    }
    _write_json(formal, {"plan_metadata": {"as_of_date": "2026-01-05"}, "diagnostics": {"market_env": evidence}})

    bound = svc._formal_market_env_evidence(
        formal_plan_path=formal,
        as_of_date="2026-01-05",
    )

    assert bound["model_version"] == "market_env_v1"
    assert bound["replay_bound"] is True


def test_formal_market_env_evidence_missing_is_explicitly_unavailable(tmp_path: Path) -> None:
    formal = tmp_path / "formal.json"
    _write_json(formal, {"plan_metadata": {"as_of_date": "2026-01-05"}, "diagnostics": {}})

    bound = svc._formal_market_env_evidence(
        formal_plan_path=formal,
        as_of_date="2026-01-05",
    )

    assert bound["status"] == "unavailable"
    assert bound["replay_bound"] is True


def test_prepare_day_uses_isolated_r_and_a_accounts_then_publishes_outbox(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-05"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-05",
                "generated_at": "2026-01-05T15:01:00+08:00",
            }
        },
    )
    _patch_enabled_policy(monkeypatch)
    observed_lanes: list[str] = []

    def _ensure(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        lane = str(kwargs["lane_id"])
        observed_lanes.append(lane)
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-05_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-05"},
        )
        return {
            "cash": 100000.0,
            "seats": {},
            "research_account_identity": {
                "lane_id": lane,
                "seed_state_digest": "same-seed",
                "research_only": True,
            },
        }, {"status": "seeded"}

    def _account_input(**kwargs: object) -> tuple[dict[str, object], dict[str, object], list[str]]:
        lane = Path(str(kwargs["a_track_account_root"])).name
        return {}, {"lane_id": lane, "seed_state_digest": "same-seed"}, []

    monkeypatch.setattr(svc, "_ensure_lane_account_for_day", _ensure)
    monkeypatch.setattr(svc, "build_ai_trading_decision_account_input", _account_input)
    monkeypatch.setattr(
        svc,
        "_generate_policy_raw_plan",
        lambda **kwargs: {"status": "published", "path": Path(str(kwargs["target_root"])).as_posix()},
    )
    monkeypatch.setattr(svc, "build_ai_trading_decision_request", lambda **_kwargs: _compact_request())
    monkeypatch.setattr(
        svc,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published", "request_id": REQUEST_ID},
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=selector,
        seed_account_root=project / "seed",
        project_root=project,
        research_root=research,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert observed_lanes == ["R", "A"]
    assert result["outbox"] == {"status": "published", "request_id": REQUEST_ID}


def test_prepare_day_two_infers_common_previous_account_day(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-06"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-06",
                "generated_at": "2026-01-06T15:01:00+08:00",
            }
        },
    )
    for lane in ("R", "A"):
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-05_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-05"},
        )
    _patch_enabled_policy(monkeypatch)
    observed_previous: list[str | None] = []
    observed_market_snapshots: list[object] = []
    observed_execution_symbols: list[list[str]] = []
    market_snapshot = {
        "schema_version": "named_seat_execution_market_snapshot_v1",
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
    }

    monkeypatch.setattr(svc, "_validate_existing_plan_root", lambda **_kwargs: None)
    monkeypatch.setattr(
        svc,
        "seal_ai_trading_decision_execution_selection",
        lambda **_kwargs: {"status": "sealed"},
    )
    monkeypatch.setattr(
        svc,
        "_load_sealed_selection_plan_root",
        lambda **_kwargs: research / "plans" / "A" / "fallback" / "2026-01-05",
    )
    monkeypatch.setattr(
        svc,
        "_plan_order_symbols",
        lambda root: (
            ["000001.SZ"]
            if "/plans/R/" in Path(root).as_posix()
            else ["300001.SZ"]
        ),
    )

    def _market_snapshot(**kwargs: object) -> dict[str, object]:
        symbols = kwargs.get("symbols")
        assert isinstance(symbols, list)
        observed_execution_symbols.append([str(item) for item in symbols])
        return market_snapshot

    monkeypatch.setattr(
        svc,
        "build_named_seat_execution_market_snapshot",
        _market_snapshot,
    )

    def _ensure(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        lane = str(kwargs["lane_id"])
        previous = kwargs.get("previous_as_of_date")
        observed_previous.append(str(previous) if previous is not None else None)
        observed_market_snapshots.append(kwargs.get("execution_market_snapshot"))
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-06_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-06"},
        )
        return {
            "cash": 100000.0,
            "seats": {},
            "research_account_identity": {
                "lane_id": lane,
                "seed_state_digest": "same-seed",
                "research_only": True,
            },
        }, {
            "status": "advanced",
            "execution": {
                "execution_input_identity": {
                    "market_snapshot_digest": svc._content_digest(market_snapshot),
                }
            },
        }

    monkeypatch.setattr(svc, "_ensure_lane_account_for_day", _ensure)
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_account_input",
        lambda **kwargs: (
            {},
            {
                "lane_id": Path(str(kwargs["a_track_account_root"])).name,
                "seed_state_digest": "same-seed",
            },
            [],
        ),
    )
    monkeypatch.setattr(
        svc,
        "_generate_policy_raw_plan",
        lambda **kwargs: {"status": "published", "path": Path(str(kwargs["target_root"])).as_posix()},
    )
    compact = _compact_request()
    compact["decision_clock"] = {
        "as_of_date": "2026-01-06",
        "decision_cutoff": "2026-01-06T15:01:00+08:00",
        "execution_date": "2026-01-07",
    }
    pipeline_calls: list[tuple[str, dict[str, object]]] = []

    def _maintain_watch(**kwargs: object) -> dict[str, object]:
        pipeline_calls.append(("watch", dict(kwargs)))
        return {
            "status": "completed",
            "as_of_date": "2026-01-06",
            "research_only": True,
            "automatic_buy": False,
        }

    def _build_request(**kwargs: object) -> dict[str, object]:
        pipeline_calls.append(("request", dict(kwargs)))
        return compact

    monkeypatch.setattr(svc, "run_ai_stock_watch_maintenance", _maintain_watch)
    monkeypatch.setattr(svc, "build_ai_trading_decision_request", _build_request)
    monkeypatch.setattr(
        svc,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published", "request_id": REQUEST_ID},
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-06",
        selector_snapshot_path=selector,
        seed_account_root=project / "seed",
        project_root=project,
        research_root=research,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert observed_previous == ["2026-01-05", "2026-01-05"]
    assert observed_market_snapshots == [market_snapshot, market_snapshot]
    assert observed_execution_symbols == [["000001.SZ", "300001.SZ"]]
    assert [name for name, _kwargs in pipeline_calls] == ["watch", "request"]
    watch_kwargs = pipeline_calls[0][1]
    request_kwargs = pipeline_calls[1][1]
    assert watch_kwargs["account_path"] == (
        research
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json"
    )
    assert watch_kwargs["watch_root"] == research / "watchlist"
    assert request_kwargs["stock_watch_root"] == research / "watchlist"
    assert result["stock_watch_maintenance"]["status"] == "completed"


def test_prepare_resumes_missing_a_day_without_repeating_completed_r(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-06"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-06",
                "generated_at": "2026-01-06T15:01:00+08:00",
            }
        },
    )
    for lane in ("R", "A"):
        _write_json(
            research / "accounts" / lane / "account_epoch.json",
            {
                "source": "production_aligned_replay.rolling_research_initial_seed_v2",
                "research_only": True,
                "lane_id": lane,
                "seed_state_digest": "same-seed",
                "epoch_id": f"research_{lane.lower()}_20260105_same",
            },
        )
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-05_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-05"},
        )
    _write_json(
        research
        / "accounts"
        / "R"
        / "account_snapshot_history"
        / "2026-01-06_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-06"},
    )
    market_snapshot = {
        "schema_version": "named_seat_execution_market_snapshot_v1",
        "plan_date": "2026-01-05",
        "execution_date": "2026-01-06",
        "calendar": {},
        "daily_by_symbol": {},
        "limits": {},
        "suspended_symbols": [],
    }
    _write_json(
        research / "execution_market_snapshots" / "2026-01-06.json",
        market_snapshot,
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(svc, "_validate_existing_plan_root", lambda **_kwargs: None)
    monkeypatch.setattr(
        svc,
        "seal_ai_trading_decision_execution_selection",
        lambda **_kwargs: {"status": "sealed"},
    )
    monkeypatch.setattr(
        svc,
        "_load_sealed_selection_plan_root",
        lambda **_kwargs: research / "plans" / "A" / "fallback" / "2026-01-05",
    )
    monkeypatch.setattr(svc, "_plan_order_symbols", lambda _root: [])

    def _account_config(**kwargs: object) -> dict[str, object]:
        lane = Path(str(kwargs["account_root"])).name
        return {
            "cash": 100000.0,
            "seats": {},
            "research_account_identity": {
                "research_only": True,
                "lane_id": lane,
                "seed_state_digest": "same-seed",
            },
        }

    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", _account_config)
    ensure_calls: list[str] = []

    def _ensure(**kwargs: object) -> tuple[dict[str, object], dict[str, object]]:
        lane = str(kwargs["lane_id"])
        ensure_calls.append(lane)
        config = _account_config(account_root=research / "accounts" / lane)
        if lane == "R":
            return config, {"status": "already_advanced"}
        assert kwargs["execution_market_snapshot"] == market_snapshot
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-06_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-06"},
        )
        return config, {
            "status": "advanced",
            "execution": {
                "execution_input_identity": {
                    "market_snapshot_digest": svc._content_digest(market_snapshot),
                }
            },
        }

    monkeypatch.setattr(svc, "_ensure_lane_account_for_day", _ensure)
    monkeypatch.setattr(
        svc,
        "prepare_rolling_research_account",
        lambda **_kwargs: pytest.fail("completed R must not be reseeded"),
    )
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_account_input",
        lambda **_kwargs: (
            {},
            {"lane_id": "A", "seed_state_digest": "same-seed"},
            [],
        ),
    )
    monkeypatch.setattr(
        svc,
        "_generate_policy_raw_plan",
        lambda **kwargs: {"status": "published", "path": Path(str(kwargs["target_root"])).as_posix()},
    )
    compact = _compact_request()
    compact["decision_clock"] = {
        "as_of_date": "2026-01-06",
        "decision_cutoff": "2026-01-06T15:01:00+08:00",
        "execution_date": "2026-01-07",
    }
    request_calls: list[dict[str, object]] = []
    monkeypatch.setattr(
        svc,
        "run_ai_stock_watch_maintenance",
        lambda **_kwargs: (_ for _ in ()).throw(ValueError("watch_fixture_missing")),
    )
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_request",
        lambda **kwargs: request_calls.append(dict(kwargs)) or compact,
    )
    monkeypatch.setattr(
        svc,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published", "request_id": REQUEST_ID},
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-06",
        selector_snapshot_path=selector,
        seed_account_root=project / "fixture-seed",
        project_root=project,
        research_root=research,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert ensure_calls == ["R", "A"]
    assert result["account_steps"]["R"]["status"] == "already_advanced"
    assert result["account_steps"]["A"]["status"] == "advanced"
    assert len(request_calls) == 1
    assert result["stock_watch_maintenance"]["status"] == "failed_nonblocking"
    assert result["stock_watch_maintenance"]["reason"] == "ValueError:watch_fixture_missing"


def test_prepare_resumes_first_day_when_r_seed_completed_before_a(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    selector = project / "selector.json"
    formal = project / "formal.json"
    _write_json(selector, {"as_of_date": "2026-01-05"})
    _write_json(
        formal,
        {
            "plan_metadata": {
                "as_of_date": "2026-01-05",
                "generated_at": "2026-01-05T15:01:00+08:00",
            }
        },
    )
    _write_json(
        research / "accounts" / "R" / "account_epoch.json",
        {
            "source": "production_aligned_replay.rolling_research_initial_seed_v2",
            "research_only": True,
            "lane_id": "R",
            "seed_state_digest": "same-seed",
            "epoch_id": "research_r_20260105_same",
        },
    )
    _write_json(
        research
        / "accounts"
        / "R"
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-05"},
    )
    _patch_enabled_policy(monkeypatch)

    def _account_config(**kwargs: object) -> dict[str, object]:
        lane = Path(str(kwargs["account_root"])).name
        return {
            "cash": 100000.0,
            "seats": {},
            "research_account_identity": {
                "research_only": True,
                "lane_id": lane,
                "seed_state_digest": "same-seed",
            },
        }

    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", _account_config)
    prepare_calls: list[str] = []

    def _prepare_account(**kwargs: object) -> dict[str, object]:
        lane = str(kwargs["lane_id"])
        prepare_calls.append(lane)
        if lane == "A":
            _write_json(
                research / "accounts" / lane / "account_epoch.json",
                {
                    "source": "production_aligned_replay.rolling_research_initial_seed_v2",
                    "research_only": True,
                    "lane_id": lane,
                    "seed_state_digest": "same-seed",
                    "epoch_id": "research_a_20260105_same",
                },
            )
            _write_json(
                research
                / "accounts"
                / lane
                / "account_snapshot_history"
                / "2026-01-05_account_snapshot.json",
                {"status": "ok", "as_of_date": "2026-01-05"},
            )
        return {
            "status": "ok",
            "research_account_identity": {
                "research_only": True,
                "lane_id": lane,
                "seed_state_digest": "same-seed",
            },
        }

    monkeypatch.setattr(svc, "prepare_rolling_research_account", _prepare_account)
    monkeypatch.setattr(
        svc,
        "build_ai_trading_decision_account_input",
        lambda **_kwargs: (
            {},
            {"lane_id": "A", "seed_state_digest": "same-seed"},
            [],
        ),
    )
    monkeypatch.setattr(
        svc,
        "_generate_policy_raw_plan",
        lambda **kwargs: {"status": "published", "path": Path(str(kwargs["target_root"])).as_posix()},
    )
    monkeypatch.setattr(svc, "build_ai_trading_decision_request", lambda **_kwargs: _compact_request())
    monkeypatch.setattr(
        svc,
        "publish_ai_trading_decision_outbox",
        lambda **_kwargs: {"status": "published", "request_id": REQUEST_ID},
    )

    result = svc.prepare_ai_trading_decision_shadow_day(
        as_of_date="2026-01-05",
        selector_snapshot_path=selector,
        seed_account_root=project / "fixture-seed",
        project_root=project,
        research_root=research,
        formal_plan_path=formal,
    )

    assert result["status"] == "prepared"
    assert prepare_calls == ["R", "A"]
    assert result["account_steps"]["R"]["status"] == "already_advanced"
    assert result["account_steps"]["A"]["status"] == "already_advanced"


def test_prepare_rejects_existing_lane_seed_mismatch_before_advancement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    for lane in ("R", "A"):
        _write_json(
            research / "accounts" / lane / "account_epoch.json",
            {"research_only": True, "lane_id": lane},
        )
        _write_json(
            research
            / "accounts"
            / lane
            / "account_snapshot_history"
            / "2026-01-05_account_snapshot.json",
            {"status": "ok", "as_of_date": "2026-01-05"},
        )
    _patch_enabled_policy(monkeypatch)

    def _account_config(**kwargs: object) -> dict[str, object]:
        lane = Path(str(kwargs["account_root"])).name
        return {
            "research_account_identity": {
                "research_only": True,
                "lane_id": lane,
                "seed_state_digest": f"seed-{lane}",
            }
        }

    monkeypatch.setattr(svc, "build_account_config_from_rolling_snapshot", _account_config)
    monkeypatch.setattr(
        svc,
        "_ensure_lane_account_for_day",
        lambda **_kwargs: pytest.fail("seed mismatch must fail before advancement"),
    )

    with pytest.raises(ValueError, match="shadow_lane_seed_state_digest_mismatch"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-06",
            selector_snapshot_path=project / "unused-selector.json",
            seed_account_root=project / "fixture-seed",
            project_root=project,
            research_root=research,
            formal_plan_path=project / "unused-formal.json",
        )


def test_canonical_research_root_rejects_nonformal_seed_account_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _patch_enabled_policy(monkeypatch)

    with pytest.raises(ValueError, match="ai_shadow_canonical_seed_account_root_invalid"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-05",
            selector_snapshot_path=project / "unused-selector.json",
            seed_account_root=project / "not-formal-account",
            project_root=project,
            research_root=project / svc.DEFAULT_RESEARCH_ROOT,
            formal_plan_path=project / "unused-formal.json",
        )


def test_nondefault_nontest_research_root_rejects_fixture_seed_account_root(
    tmp_path: Path,
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    custom_research_root = project / "runtime_data" / "research" / "custom-shadow"
    formal_account_root = project / "runtime_data" / "accounting"

    assert svc._resolve_seed_account_root(
        project_root=project,
        research_root=custom_research_root,
        seed_account_root=formal_account_root,
    ) == formal_account_root

    with pytest.raises(ValueError, match="ai_shadow_canonical_seed_account_root_invalid"):
        svc._resolve_seed_account_root(
            project_root=project,
            research_root=custom_research_root,
            seed_account_root=project / "fixture-seed",
        )


def test_existing_lane_epoch_is_not_reseeded_from_later_formal_account_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    account_root = research / "accounts" / "R"
    _write_json(
        account_root / "account_epoch.json",
        {
            "source": "production_aligned_replay.rolling_research_initial_seed_v2",
            "research_only": True,
            "lane_id": "R",
            "seed_state_digest": "original-seed",
            "epoch_id": "research_r_20260105_original",
        },
    )
    _write_json(
        account_root
        / "account_snapshot_history"
        / "2026-01-07_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-07"},
    )
    changed_formal_seed = project / "formal-account"
    _write_json(
        changed_formal_seed
        / "account_snapshot_history"
        / "2026-01-07_account_snapshot.json",
        {"status": "ok", "as_of_date": "2026-01-07", "cash": 1.0},
    )
    monkeypatch.setattr(
        svc,
        "prepare_rolling_research_account",
        lambda **_kwargs: pytest.fail("an existing lane must not be reseeded"),
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 100000.0,
            "research_account_identity": {
                "research_only": True,
                "lane_id": "R",
                "seed_state_digest": "original-seed",
            },
        },
    )

    account_config, result = svc._ensure_lane_account_for_day(
        project_root=project,
        research_root=research,
        seed_account_root=changed_formal_seed,
        lane_id="R",
        as_of_date="2026-01-07",
        previous_as_of_date="2026-01-06",
        execution_market_snapshot=None,
    )

    assert account_config["research_account_identity"] == {
        "research_only": True,
        "lane_id": "R",
        "seed_state_digest": "original-seed",
    }
    assert result["status"] == "already_advanced"
    assert result["prepared"] == {
        "status": "existing_epoch",
        "account_snapshot_root": account_root.as_posix(),
        "research_account_identity": {
            "research_only": True,
            "lane_id": "R",
            "seed_state_digest": "original-seed",
        },
        "resumed": True,
        "facts_only": True,
    }


def test_prepare_rejects_half_initialized_lane_epochs_before_other_reads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_json(
        research / "accounts" / "R" / "account_epoch.json",
        {"research_only": True, "lane_id": "R"},
    )
    _patch_enabled_policy(monkeypatch)

    with pytest.raises(
        ValueError,
        match="shadow_lane_account_epoch_presence_misaligned",
    ):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-06",
            selector_snapshot_path=project / "unused-selector.json",
            seed_account_root=project / "unused-seed",
            project_root=project,
            research_root=research,
            formal_plan_path=project / "unused-formal.json",
        )


def test_prepare_rejects_misaligned_r_and_a_account_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_json(
        research
        / "accounts"
        / "R"
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        {"status": "ok"},
    )
    _write_json(
        research
        / "accounts"
        / "A"
        / "account_snapshot_history"
        / "2026-01-04_account_snapshot.json",
        {"status": "ok"},
    )
    _patch_enabled_policy(monkeypatch)

    with pytest.raises(ValueError, match="shadow_lane_account_history_misaligned"):
        svc.prepare_ai_trading_decision_shadow_day(
            as_of_date="2026-01-06",
            selector_snapshot_path=project / "unused.json",
            seed_account_root=project / "seed",
            project_root=project,
            research_root=research,
            formal_plan_path=project / "unused-formal.json",
        )


def test_resolve_previous_allows_interrupted_empty_lane_without_epoch(
    tmp_path: Path,
) -> None:
    research = tmp_path / "research"
    _write_json(
        research
        / "accounts"
        / "R"
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        {"status": "ok"},
    )

    resolved = svc._resolve_previous_as_of_date(
        research_root=research,
        as_of_date="2026-01-06",
        explicit_previous_as_of_date=None,
    )

    assert resolved == "2026-01-05"


def test_resolve_previous_rejects_empty_lane_with_epoch(
    tmp_path: Path,
) -> None:
    research = tmp_path / "research"
    _write_json(
        research
        / "accounts"
        / "R"
        / "account_snapshot_history"
        / "2026-01-05_account_snapshot.json",
        {"status": "ok"},
    )
    _write_json(
        research / "accounts" / "A" / "account_epoch.json",
        {"research_only": True},
    )

    with pytest.raises(ValueError, match="shadow_lane_account_history_misaligned"):
        svc._resolve_previous_as_of_date(
            research_root=research,
            as_of_date="2026-01-06",
            explicit_previous_as_of_date=None,
        )


def test_execution_selection_prefers_validated_plan_and_is_idempotent(tmp_path: Path) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID},
    )

    first = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    second = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert first["selection_source"] == "validated"
    assert first["request_id"] == REQUEST_ID
    assert first["selected_plan_path"] == (
        f"plans/A/validated/2026-01-05/{REQUEST_ID}"
    )
    assert first["write_status"] == "published"
    assert second["write_status"] == "exists"


def test_execution_selection_loads_with_relative_project_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "validated",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "validated", "request_id": REQUEST_ID},
    )
    monkeypatch.chdir(project)

    sealed = svc.seal_ai_trading_decision_execution_selection(
        project_root=".",
        research_root="ai_trading/test/ai_trading_decision",
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    selected = svc._load_sealed_selection_plan_root(
        research_root=Path("ai_trading/test/ai_trading_decision"),
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert sealed["selected_plan_path"] == (
        f"plans/A/validated/2026-01-05/{REQUEST_ID}"
    )
    assert selected.resolve() == validated.resolve()


def test_execution_selection_skips_stale_validated_artifact(tmp_path: Path) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    validated = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    _write_plan_root(validated, plan_kind="a_validated", request_id=REQUEST_ID)
    _write_json(
        research / "history" / "2026-01-05" / REQUEST_ID / "manifest.json",
        {
            "status": "stale",
            "research_only": True,
            "request_id": REQUEST_ID,
            "as_of_date": "2026-01-05",
        },
    )
    _write_json(
        research / "inbox" / REQUEST_ID / "validator_receipt.json",
        {"status": "rejected", "request_id": REQUEST_ID},
    )

    selected = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert selected["selection_source"] == "fallback"

    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    selection["selection_source"] = "validated"
    selection["request_id"] = REQUEST_ID
    selection["selected_plan_path"] = "plans/A/validated/2026-01-05/" + REQUEST_ID
    selection["selected_plan_content_digest"] = svc._plan_root_digest(validated)
    _write_json(selection_path, selection)
    with pytest.raises(ValueError, match="a_execution_selection_validated_artifact_invalid"):
        svc._load_sealed_selection_plan_root(
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_execution_selection_falls_back_and_rejects_changed_plan(tmp_path: Path) -> None:
    project, research = _project_and_research(tmp_path)
    fallback = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback)
    selected = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    assert selected["selection_source"] == "fallback"

    payload = json.loads((fallback / "trading_plan_stable.json").read_text(encoding="utf-8"))
    payload["trading_plan"]["orders"] = [{"symbol": "000001.SZ"}]
    _write_json(fallback / "trading_plan_stable.json", payload)
    with pytest.raises(ValueError, match="immutable_json_content_conflict"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=research,
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_execution_selection_accepts_prior_request_bound_fallback_on_prepare_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    fallback = research / "plans" / "A" / "fallback" / "2026-01-05"
    _write_plan_root(fallback)
    monkeypatch.setattr(
        svc,
        "_request_identity_from_outbox",
        lambda **_kwargs: {
            "request_id": REQUEST_ID,
            "ai_input_fingerprint": "a" * 64,
            "policy_version": "policy-v1",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
        },
    )

    finalized = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=REQUEST_ID,
        use_validated=False,
    )
    retried = svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )

    assert finalized["selection_source"] == "fallback"
    assert finalized["request_id"] == REQUEST_ID
    assert retried["write_status"] == "exists"
    assert retried["request_id"] == REQUEST_ID


def test_finalize_materializes_ai_targets_with_public_order_builder(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {
            "cash": 200000.0,
            "total_value": 200000.0,
            "seats": {trader: {"positions": {}} for trader in TRADERS},
        },
    )
    monkeypatch.setattr(
        svc,
        "build_replay_plan_generation_config",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    captured_signals: list[dict[str, object]] = []

    def _orders(**kwargs: object) -> tuple[list[dict[str, object]], dict[str, object]]:
        signals = kwargs["signals"]
        assert isinstance(signals, dict)
        captured_signals.extend(dict(item) for item in signals.values())
        first = next(iter(signals.values()))
        assert isinstance(first, dict)
        return (
            [
                {
                    "symbol": first["symbol"],
                    "action": "buy",
                    "quantity": 100,
                    "owner_trader": first["owner_trader"],
                    "seat_id": first["seat_id"],
                }
            ],
            {"status": "success"},
        )

    monkeypatch.setattr(svc, "build_executable_orders_from_signals", _orders)
    staging_root = (
        research
        / "plans"
        / "A"
        / "validated"
        / "2026-01-05"
        / f".{REQUEST_ID}.staging"
    )
    staging_root.mkdir(parents=True)
    (staging_root / "interrupted.tmp").write_text("partial", encoding="utf-8")

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "materialized"
    assert not staging_root.exists()
    assert repeated["status"] == "materialized"
    assert repeated["write_status"] == "exists"
    assert len(captured_signals) == 4
    assert all(row["target_position"] == pytest.approx(0.05) for row in captured_signals)
    plan_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    stable = json.loads((plan_root / "trading_plan_stable.json").read_text(encoding="utf-8"))
    final = json.loads((plan_root / "trading_plan_final.json").read_text(encoding="utf-8"))
    assert stable["shadow_plan"]["plan_kind"] == "a_validated"
    assert stable["trading_plan"]["source"] == "ai_trading_decision_target_converter_v1"
    assert stable["trading_plan"]["orders"][0]["owner_trader"] == "stable"
    assert len(final["trading_plan"]["orders"]) == 4
    assert final["trading_plan"]["source"] == "ai_trading_decision_target_converter_v1"
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    selection = json.loads(selection_path.read_text(encoding="utf-8"))
    assert selection["selection_source"] == "validated"
    assert selection["request_id"] == REQUEST_ID


@pytest.mark.parametrize("seal_before_interrupt", [False, True])
@pytest.mark.parametrize("tamper", ["none", "plan", "other_request"])
def test_finalize_resumes_after_plan_publish_before_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    seal_before_interrupt: bool,
    tamper: str,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_account_config_from_rolling_snapshot",
        lambda **_kwargs: {},
    )
    monkeypatch.setattr(
        svc,
        "build_replay_plan_generation_config",
        lambda **_kwargs: TradingPlanGenerationConfig(),
    )
    monkeypatch.setattr(
        svc,
        "_build_validated_plan_payloads",
        lambda **_kwargs: {
            f"trading_plan_{trader}.json": _shadow_plan_payload(
                trader=trader,
                as_of_date="2026-01-05",
                plan_kind="a_validated",
                request_id=REQUEST_ID,
            )
            for trader in (*TRADERS, "final")
        },
    )
    real_seal = svc._seal_selection_for_finalize

    def _interrupt_before_selection(**kwargs: object) -> dict[str, object]:
        if seal_before_interrupt:
            real_seal(**kwargs)
        raise RuntimeError("simulated_interruption_after_publish")

    monkeypatch.setattr(svc, "_seal_selection_for_finalize", _interrupt_before_selection)
    with pytest.raises(RuntimeError, match="simulated_interruption_after_publish"):
        svc.finalize_ai_trading_decision_shadow_plan(
            request_id=REQUEST_ID, project_root=project, research_root=research,
        )

    plan_root = research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    prior_digest = svc._plan_root_digest(plan_root)
    monkeypatch.setattr(svc, "_seal_selection_for_finalize", real_seal)
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    if seal_before_interrupt and tamper == "plan":
        (plan_root / "trading_plan_stable.json").write_text("{}", encoding="utf-8")
        with pytest.raises(ValueError, match="a_execution_selection_plan_content_changed"):
            svc.finalize_ai_trading_decision_shadow_plan(
                request_id=REQUEST_ID, project_root=project, research_root=research,
            )
        return
    if seal_before_interrupt and tamper == "other_request":
        selected = json.loads(selection_path.read_text(encoding="utf-8"))
        selected["request_id"] = "req-20260105-other123"
        _write_json(selection_path, selected)
        result = svc.finalize_ai_trading_decision_shadow_plan(
            request_id=REQUEST_ID, project_root=project, research_root=research,
        )
        assert result["status"] == "late_after_execution_seal"
        assert json.loads(selection_path.read_text(encoding="utf-8")) == selected
        assert svc._plan_root_digest(plan_root) == prior_digest
        return
    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID, project_root=project, research_root=research,
    )
    repeated = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID, project_root=project, research_root=research,
    )

    assert result["status"] == "materialized"
    assert result["execution_selection"]["selection_source"] == "validated"
    assert result["account_write_performed"] is False
    assert repeated["status"] == "materialized"
    assert repeated["write_status"] == "exists"
    assert svc._plan_root_digest(plan_root) == prior_digest


def test_finalize_rechecks_existing_receipt_before_reporting_materialized(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _patch_enabled_policy(monkeypatch)
    inbox = research / "inbox" / REQUEST_ID
    _write_json(
        inbox / "shadow_finalize_receipt.json",
        {
            "schema_version": svc.AI_SHADOW_FINALIZE_RECEIPT_SCHEMA_VERSION,
            "status": "materialized",
            "request_id": REQUEST_ID,
            "research_only": True,
            "track_id": "A",
        },
    )
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {
            "status": "rejected",
            "errors": ["runner_required_flags_mismatch"],
        },
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    assert result["account_write_performed"] is False
    assert result["validation"]["errors"] == ["runner_required_flags_mismatch"]
    assert result["existing_finalize_receipt"]["status"] == "materialized"


def test_finalize_terminal_rejection_seals_named_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    _write_json(
        research / "inbox" / REQUEST_ID / "runner_receipt.json",
        {"request_id": REQUEST_ID, "status": "failed"},
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "rejected", "errors": ["runner_failed"]},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    selection = result["execution_selection"]
    assert isinstance(selection, dict)
    assert selection["selection_source"] == "fallback"
    assert selection["request_id"] == REQUEST_ID
    assert selection["ai_input_fingerprint"] == "a" * 64
    assert selection["policy_version"] == "policy-v1"


def test_finalize_rejection_reuses_existing_execution_selection(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    existing_request_id = "req-20260105-existing1"
    rejected_request_id = "req-20260105-rejected1"
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "_request_identity_from_outbox",
        lambda **_kwargs: {
            "request_id": existing_request_id,
            "ai_input_fingerprint": "a" * 64,
            "policy_version": "policy-v1",
            "plan_date": "2026-01-05",
            "execution_date": "2026-01-06",
        },
    )
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
        request_id=existing_request_id,
        use_validated=False,
    )
    selection_path = research / "execution_selections" / "A" / "2026-01-06.json"
    original_selection = json.loads(selection_path.read_text(encoding="utf-8"))
    _write_json(
        research / "outbox" / f"{rejected_request_id}.json",
        {
            "request_id": rejected_request_id,
            "compact_request": _compact_request(),
            "policy": {"policy_version": "policy-v1"},
        },
    )
    _write_json(
        research / "inbox" / rejected_request_id / "runner_receipt.json",
        {"request_id": rejected_request_id, "status": "failed"},
    )
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "rejected", "errors": ["runner_failed"]},
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=rejected_request_id,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "validation_rejected"
    selection = result["execution_selection"]
    assert isinstance(selection, dict)
    assert selection["write_status"] == "exists"
    assert selection["selection_resolution"] == "already_sealed"
    assert selection["request_id"] == existing_request_id
    assert json.loads(selection_path.read_text(encoding="utf-8")) == original_selection
    receipt = json.loads(
        (research / "inbox" / rejected_request_id / "shadow_finalize_receipt.json")
        .read_text(encoding="utf-8")
    )
    assert receipt["status"] == "validation_rejected"
    assert receipt["account_write_performed"] is False


def test_finalize_records_late_response_without_materializing_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project, research = _project_and_research(tmp_path)
    _write_plan_root(research / "plans" / "A" / "fallback" / "2026-01-05")
    _write_validated_exchange_history(research)
    svc.seal_ai_trading_decision_execution_selection(
        project_root=project,
        research_root=research,
        plan_date="2026-01-05",
        execution_date="2026-01-06",
    )
    _patch_enabled_policy(monkeypatch)
    monkeypatch.setattr(
        svc,
        "validate_and_publish_ai_trading_decision_response",
        lambda **_kwargs: {"status": "validated"},
    )
    monkeypatch.setattr(
        svc,
        "build_executable_orders_from_signals",
        lambda **_kwargs: pytest.fail("late response must not build orders"),
    )

    result = svc.finalize_ai_trading_decision_shadow_plan(
        request_id=REQUEST_ID,
        project_root=project,
        research_root=research,
    )

    assert result["status"] == "late_after_execution_seal"
    assert result["selection_exists"] is True
    assert result["account_write_performed"] is False
    assert not (
        research / "plans" / "A" / "validated" / "2026-01-05" / REQUEST_ID
    ).exists()


def test_research_root_outside_default_or_test_tree_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="outside_allowed_roots"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=tmp_path / "outside",
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )


def test_replay_run_research_root_is_allowed(tmp_path: Path) -> None:
    project = tmp_path / "project"
    replay_root = project / "ai_trading" / "runtime" / "replay" / "runs" / "demo_001"
    replay_root.mkdir(parents=True)
    resolved = svc._resolve_research_root(project_root=project, research_root=replay_root)
    assert resolved == replay_root


def test_legacy_runtime_test_root_is_rejected(tmp_path: Path) -> None:
    project = tmp_path / "project"
    project.mkdir()
    with pytest.raises(ValueError, match="outside_allowed_roots"):
        svc.seal_ai_trading_decision_execution_selection(
            project_root=project,
            research_root=project / "runtime_data" / "test" / "legacy-ai",
            plan_date="2026-01-05",
            execution_date="2026-01-06",
        )
