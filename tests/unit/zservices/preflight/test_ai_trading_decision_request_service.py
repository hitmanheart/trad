"""
文件路径：tests/unit/zservices/preflight/test_ai_trading_decision_request_service.py
文件名：test_ai_trading_decision_request_service.py
主要功能/职责：验证 AI 组合决策 P0 compact request 的时钟、身份、RAW 完整性与泄漏边界。
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import MappingProxyType

import pytest

from zservices.preflight.ai_trading_decision_request_service import (
    _load_funding_evidence,
    _load_symbol_sector_evidence,
    _resolve_structure_intent_source,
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


def _set_fixture_mtime_before_decision_cutoff(path: Path) -> None:
    fixture_time = datetime(
        2026,
        8,
        26,
        19,
        0,
        tzinfo=timezone(timedelta(hours=8)),
    ).timestamp()
    os.utime(path, (fixture_time, fixture_time))


def _set_fixture_mtime_after_decision_cutoff(path: Path) -> None:
    fixture_time = datetime(
        2026,
        8,
        26,
        20,
        0,
        tzinfo=timezone(timedelta(hours=8)),
    ).timestamp()
    os.utime(path, (fixture_time, fixture_time))


def _write_csv(path: Path, rows: list[dict[str, object]]) -> None:
    assert rows
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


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


def test_structure_intent_source_does_not_fallback_to_late_report(tmp_path: Path) -> None:
    history_root = (
        tmp_path
        / "runtime_data"
        / "tmp"
        / "structure_intent_fullscope"
        / "structure_intent_report_history"
    )
    report_path = history_root / "2026-08-28_late_structure_intent_report.json"
    _write_json(
        report_path,
        {
            "generated_at": "2026-08-28T10:00:00+08:00",
            "status": "ready",
            "results": {
                "windows": [
                    {
                        "trade_date": "2026-08-28",
                        "status": "ready",
                        "symbol_scope": "stock_daily_symbols",
                        "symbol_readout_map": {"000001.SZ": {"score": 1}},
                    }
                ]
            },
        },
    )

    path, payload = _resolve_structure_intent_source(
        project_root=tmp_path,
        as_of_date="2026-08-28",
        decision_cutoff=datetime(2026, 8, 28, 9, 0, tzinfo=timezone(timedelta(hours=8))),
    )

    assert path is None
    assert payload is None


def _list(value: object) -> list[object]:
    assert isinstance(value, list)
    return list(value)


def _weekday_dates_ending(*, end_date: str, count: int) -> list[str]:
    cursor = date.fromisoformat(end_date)
    dates: list[str] = []
    while len(dates) < count:
        if cursor.weekday() < 5:
            dates.append(cursor.isoformat())
        cursor -= timedelta(days=1)
    return list(reversed(dates))


def _write_stock_watch_fixture(
    root: Path,
    *,
    as_of_date: str,
    symbol: str,
    watch_root: Path | None = None,
) -> None:
    resolved_watch_root = watch_root or root / "ai_trading" / "runtime" / "watchlist"
    daily = resolved_watch_root / "daily" / as_of_date
    report_path = daily / "report.json"
    report = {
        "schema_version": "ai_stock_watch_report_v1",
        "research_only": True,
        "automatic_buy": False,
        "status": "ready",
        "as_of_date": as_of_date,
        "watch_symbols": [symbol, "999999.SZ"],
        "excluded_held_symbols": [],
        "holdings_mutual_exclusion_enforced": True,
        "items": [
            {
                "symbol": symbol,
                "status": "ready",
                "historical_probabilities": {
                    "horizons": {
                        "H5": {
                            "status": "ready",
                            "sample_count": 42,
                            "fallback_level": "trend_position",
                            "direction": {
                                "up": {
                                    "probability_pct": 57.1,
                                    "wilson_95_pct": [42.2, 70.8],
                                },
                                "flat": {
                                    "probability_pct": 9.5,
                                    "wilson_95_pct": [3.8, 21.8],
                                },
                                "down": {
                                    "probability_pct": 33.4,
                                    "wilson_95_pct": [21.0, 48.5],
                                },
                            },
                            "fee_after_return": {
                                "mean": 0.02,
                                "median": 0.01,
                                "p10": -0.04,
                                "p90": 0.08,
                            },
                            "mfe": {"mean": 0.05},
                            "mae": {"mean": 0.03},
                            "max_drawdown": {"mean": 0.04},
                        }
                    }
                },
                "price_zones": {
                    "status": "ready",
                    "zones_valid": True,
                    "current_state": "trial_zone_touched",
                    "observation_zone": [9.8, 10.2],
                    "trial_zone": [9.9, 10.1],
                    "confirmation_line": 10.8,
                    "cancellation_line": 9.5,
                    "touch": {
                        "observation_zone_touched": True,
                        "trial_zone_touched": True,
                        "confirmation_line_crossed": False,
                        "cancellation_line_breached": False,
                    },
                    "event_state": {
                        "invalidated": False,
                        "reason": None,
                        "evidence_time": None,
                        "source_url": None,
                    },
                },
                "automatic_buy": False,
            },
            {
                "symbol": "999999.SZ",
                "status": "ready",
                "historical_probabilities": {"horizons": {}},
                "price_zones": {"status": "ready"},
                "automatic_buy": False,
            },
        ],
    }
    _write_json(report_path, report)
    _write_json(
        daily / "receipt.json",
        {
            "schema_version": "ai_stock_watch_maintenance_receipt_v1",
            "research_only": True,
            "automatic_buy": False,
            "status": "completed",
            "as_of_date": as_of_date,
            "report_sha256": hashlib.sha256(report_path.read_bytes()).hexdigest(),
            "watchlist_store_sha256": "b" * 64,
        },
    )
    _set_fixture_mtime_before_decision_cutoff(report_path)
    _set_fixture_mtime_before_decision_cutoff(daily / "receipt.json")


def _build_fixture(
    root: Path,
    *,
    include_complete_raw: bool = True,
    include_discovery_candidates: bool = False,
) -> JsonDict:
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
    selector_path = root / "runtime_data" / "stock_selection_history" / f"{as_of_date}_stock_selection_by_trader.json"
    _write_json(selector_path, selector)
    if include_discovery_candidates:
        candidate_symbols_by_trader: JsonDict = {}
        candidate_scores_by_trader: JsonDict = {}
        for trader_index, trader in enumerate(TRADERS):
            selector_symbol = str(
                _list(_dict(selector_by_trader[trader])["selected_symbols"])[0]
            )
            rows: list[dict[str, object]] = []
            for rank in range(1, 30):
                symbol = f"{300000 + trader_index * 100 + rank:06d}.SZ"
                if rank == 21:
                    symbol = selector_symbol
                if trader == "stable" and rank == 22:
                    symbol = "600000.SH"
                rows.append(
                    {
                        "symbol": symbol,
                        "rank": rank,
                        "score": float(100 - rank),
                        "factors": {
                            "avg_amount_60d": float(1_000_000 + rank),
                            "float_mv_billion": float(100 + rank),
                            "return_20d": float(rank / 1000),
                            "volatility_20d": float(rank / 2000),
                        },
                        "meta": {},
                    }
                )
            candidate_scores_by_trader[trader] = rows
            candidate_symbols_by_trader[trader] = [row["symbol"] for row in rows]
        candidate_history_path = (
            root
            / "runtime_data"
            / "candidate_history"
            / f"{as_of_date}_candidate_symbols_by_trader.json"
        )
        _write_json(
            candidate_history_path,
            {
                "request": {"as_of_date": as_of_date},
                "base_trade_date": as_of_date,
                "candidate_symbols_by_trader": candidate_symbols_by_trader,
                "candidate_scores_by_trader": candidate_scores_by_trader,
                "diagnostics": {},
            },
        )
        _set_fixture_mtime_before_decision_cutoff(candidate_history_path)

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
    formal_plan_path = root / "reports" / "trader_plans" / as_of_date / "trading_plan_final.json"
    _write_json(formal_plan_path, plan)
    formal_plan_content_digest = hashlib.sha256(formal_plan_path.read_bytes()).hexdigest()

    account = {
        "as_of_date": as_of_date,
        "status": "ok",
        "epoch_id": "account-v1",
        "source_event_count": 4,
        "source_events_sha256": "events-digest-v1",
        "seats": seats,
    }
    account_root = root / "runtime_data" / "research_accounts" / "ai_decision_A"
    account_path = account_root / "account_snapshot_history" / f"{as_of_date}_account_snapshot.json"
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
    raw_plan["plan_metadata"]["source_formal_plan_sha256"] = formal_plan_content_digest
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
        / "ai_trading"
        / "test"
        / "request"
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
    breadth_path = root / "runtime_data" / "market_breadth_daily_history" / f"{as_of_date}_fixture_market_breadth_daily.json"
    _write_json(breadth_path, breadth)

    eligible_symbols = ["000001.SZ", "000002.SZ", "000003.SZ", "000004.SZ", "600000.SH"]
    for source_date in _weekday_dates_ending(end_date=as_of_date, count=61):
        _write_csv(
            root
            / "trad_data"
            / "unified"
            / "raw"
            / "stock"
            / "stock_daily"
            / "daily"
            / f"{source_date.replace('-', '')}_stock_daily.csv",
            [
                {
                    "trade_date": source_date,
                    "symbol": symbol,
                    "open": 10.0,
                    "high": 10.2,
                    "low": 9.8,
                    "close": 10.1,
                    "pct_chg": 1.0,
                    "volume": 1000.0,
                    "amount": 10100.0,
                }
                for symbol in [*eligible_symbols, "999999.SZ"]
            ],
        )
    stock_behavior_fields = {
        "amplitude_mean_20d": 0.03,
        "gap_up_freq_20d": 0.1,
        "limit_up_like_freq_60d": 0.0,
        "long_upper_shadow_freq_20d": 0.15,
        "long_lower_shadow_freq_20d": 0.05,
        "turnover_spike_freq_20d": 0.2,
        "return_skew_20d": -0.1,
        "crash_tail_ratio_20d": 0.05,
        "volume_ratio_10d": 1.1,
        "relative_strength_20d": 0.04,
        "amount_ratio_10v10": 1.2,
        "volume_ratio_10v10": 1.15,
        "energy_confirm_uptrend": 0.6,
        "energy_stall_risk": 0.1,
        "quiet_pullback_quality": 0.7,
    }
    behavior_rows = [
        {
            "trade_date": as_of_date,
            "symbol": symbol,
            "feature_version": "stock_behavior_features_v2",
            **stock_behavior_fields,
            "ready_flag": 1,
            "missing_reason": "",
            "source_window_start": "2026-06-01",
            "source_window_end": as_of_date,
        }
        for symbol in [*eligible_symbols, "999999.SZ"]
    ]
    behavior_daily_path = root / "trad_data" / "unified" / "derived" / "stock_behavior" / "daily" / "20260826_stock_behavior.csv"
    _write_csv(behavior_daily_path, behavior_rows)
    behavior_manifest_path = root / "trad_data" / "unified" / "derived" / "stock_behavior" / "manifest" / "20260826_stock_behavior_manifest.json"
    _write_json(
        behavior_manifest_path,
        {
            "status": "ready",
            "schema_version": "stock_behavior_v1",
            "feature_version": "stock_behavior_features_v2",
            "trade_date": "20260826",
            "trade_date_iso": as_of_date,
            "generated_at_utc": "2026-08-26T11:40:00+00:00",
            "feature_columns": list(stock_behavior_fields),
            "daily_path": "/app/" + behavior_daily_path.relative_to(root).as_posix(),
            "manifest_path": "/app/" + behavior_manifest_path.relative_to(root).as_posix(),
        },
    )

    structure_symbol_map = {
        symbol: {
            "trade_date": as_of_date,
            "risk_flags": ["distribution_watch"] if symbol == "000001.SZ" else [],
            "structure_scores": {
                "startup_strength": 0.6,
                "pullback_quality": 0.7,
                "distribution_risk_score": 0.2,
                "breakdown_risk_score": 0.1,
            },
            "row_status": "ready",
            "coverage_ratio": 1.0,
            "coverage_ratio_bucket": "high",
            "missing_required_features": [],
            "freshness_days": 0,
            "future_return_5d": 9.9,
            "feature_preview": {"future_max_drawdown_5d": -9.9},
        }
        for symbol in [*eligible_symbols, "999999.SZ"]
    }
    structure_path = root / "runtime_data" / "tmp" / "structure_intent_fullscope" / "structure_intent_report_history" / "2026-08-26_fixture_structure_intent_report.json"
    _write_json(
        structure_path,
        {
            "schema_version": "structure_intent_phase1a_probe_v2",
            "generated_at": "2026-08-26T11:45:00+00:00",
            "status": "ready",
            "research_only": True,
            "facts_only": True,
            "results": {
                "windows": [
                    {
                        "status": "ready",
                        "trade_date": as_of_date,
                        "symbol_scope": "stock_daily_symbols",
                        "symbol_readout_map": structure_symbol_map,
                    }
                ]
            },
        },
    )

    sector_path = root / "runtime_data" / "sector_resonance_daily_history" / "2026-08-26_sector_resonance_daily.json"
    _write_json(
        sector_path,
        {
            "schema_version": "sector_resonance_daily_v1",
            "generated_at": "2026-08-26T11:43:00+00:00",
            "status": "ready",
            "as_of_date": as_of_date,
            "source_trade_date": as_of_date,
            "research_only": True,
            "facts_only": True,
            "latest": {
                "sector_heat_resonance_score": 0.3,
                "sector_breadth_ratio": 0.7,
                "sector_concentration_hhi": 0.02,
            },
        },
    )

    return {
        "as_of_date": as_of_date,
        "formal_plan_path": formal_plan_path,
        "raw_plan_path": raw_plan_path,
        "account_root": account_root,
        "account_path": account_path,
    }


def _build_request(
    root: Path,
    fixture: Mapping[str, object],
    *,
    stock_watch_root: Path | None = None,
) -> JsonDict:
    return build_ai_trading_decision_request(
        as_of_date=str(fixture["as_of_date"]),
        project_root=root,
        formal_plan_path=Path(str(fixture["formal_plan_path"])),
        raw_plan_path=Path(str(fixture["raw_plan_path"])),
        a_track_account_root=Path(str(fixture["account_root"])),
        a_track_account_snapshot_path=Path(str(fixture["account_path"])),
        stock_watch_root=stock_watch_root,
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
    assert account_inputs == {trader: _dict(_dict(trader_inputs[trader])["account"]) for trader in TRADERS}


def test_public_account_input_projects_unified_a_account_to_all_style_agents(
    tmp_path: Path,
) -> None:
    account_root = tmp_path / "ai_trading" / "runtime" / "accounts" / "A"
    snapshot_path = (
        account_root
        / "account_snapshot_history"
        / "2026-09-09_account_snapshot.json"
    )
    _write_json(
        account_root / "account_epoch.json",
        {
            "epoch_id": "a-unified-v1",
            "research_only": True,
            "lane_id": "A",
            "seed_state_digest": "seed-digest-a",
        },
    )
    _write_json(
        snapshot_path,
        {
            "as_of_date": "2026-09-09",
            "status": "ok",
            "epoch_id": "a-unified-v1",
            "source_event_count": 1,
            "source_events_sha256": "events-digest-v1",
            "cash": 91065.403,
            "positions": {"002050.SZ": {"shares": 400.0}},
            "seats": {
                "A": {
                    "cash": 91065.403,
                    "positions": {
                        "002050.SZ": {
                            "shares_total": 400.0,
                            "sellable_shares": 400.0,
                            "locked_shares_today": 0.0,
                            "avg_cost": 35.5771,
                        }
                    },
                },
                **{trader: {"cash": 0.0, "positions": {}} for trader in TRADERS},
            },
            "evidence": {
                "research_only": True,
                "lane_id": "A",
                "seed_state_digest": "seed-digest-a",
            },
        },
    )

    account_inputs, identity, blockers = build_ai_trading_decision_account_input(
        project_root=tmp_path,
        a_track_account_root=account_root,
        a_track_account_snapshot_path=snapshot_path,
        as_of_date="2026-09-09",
        account_snapshot_validator=_AccountValidator(),
    )

    assert blockers == []
    assert identity["account_scope"] == "unified_a_account"
    expected = {
        "cash": 91065.403,
        "positions": [
            {
                "symbol": "002050.SZ",
                "shares_total": 400.0,
                "sellable_shares": 400.0,
                "locked_shares_today": 0.0,
                "avg_cost": 35.5771,
            }
        ],
    }
    assert account_inputs == {trader: expected for trader in TRADERS}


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
    assert first["schema_version"] == "ai_trading_decision_compact_request_v4"
    assert first["input_schema_version"] == "ai_trading_decision_input_v4"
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
    assert stable["discovery_candidates"] == []
    assert _list(stable["policy_raw_target_rows"]) == [
        {
            "symbol": "000001.SZ",
            "slot_index": 0,
            "rl_target_position_seat_local": 0.2,
            "confidence": 0.7,
            "effective_selection_score": 0.8,
        }
    ]
    style_profile = _dict(stable["style_profile"])
    assert style_profile["trader_type"] == "stable"
    assert style_profile["style_goal"] == "stable-style"
    for trader in TRADERS:
        assert _dict(_dict(traders[trader])["style_profile"])["trader_type"] == trader
    evidence = _dict(model_input["evidence"])
    assert evidence["as_of_date"] == "2026-08-26"
    assert _dict(evidence["sector_resonance"]) == {
        "as_of_date": "2026-08-26",
        "sector_heat_resonance_score": 0.3,
        "sector_breadth_ratio": 0.7,
        "sector_concentration_hhi": 0.02,
    }
    evidence_symbols = _dict(evidence["symbols"])
    assert set(evidence_symbols) == {
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
        "000004.SZ",
        "600000.SH",
    }
    assert "999999.SZ" not in serialized
    stable_evidence = _dict(evidence_symbols["000001.SZ"])
    stock_behavior = _dict(stable_evidence["stock_behavior"])
    assert stock_behavior["feature_version"] == "stock_behavior_features_v2"
    assert stock_behavior["ready"] is True
    assert stock_behavior["volume_ratio_10v10"] == 1.15
    price_position = _dict(stable_evidence["price_position"])
    assert price_position == {
        "last_close": 10.1,
        "return_5d": round(1.01**5 - 1.0, 10),
        "return_10d": round(1.01**10 - 1.0, 10),
        "return_20d": round(1.01**20 - 1.0, 10),
        "return_60d": round(1.01**60 - 1.0, 10),
        "close_to_ma5_pct": round(
            1.01**60 / (sum(1.01**index for index in range(56, 61)) / 5.0)
            - 1.0,
            10,
        ),
        "close_to_ma10_pct": round(
            1.01**60 / (sum(1.01**index for index in range(51, 61)) / 10.0)
            - 1.0,
            10,
        ),
        "close_to_ma20_pct": round(
            1.01**60 / (sum(1.01**index for index in range(41, 61)) / 20.0)
            - 1.0,
            10,
        ),
        "close_to_ma60_pct": round(
            1.01**60 / (sum(1.01**index for index in range(1, 61)) / 60.0)
            - 1.0,
            10,
        ),
        "drawdown_from_60d_high": 0.0,
    }
    structure_intent = _dict(stable_evidence["structure_intent"])
    assert structure_intent == {
        "risk_flags": ["distribution_watch"],
        "row_status": "ready",
        "coverage_ratio_bucket": "high",
        "missing_required_features": [],
        "structure_scores": {
            "startup_strength": 0.6,
            "pullback_quality": 0.7,
            "distribution_risk_score": 0.2,
            "breakdown_risk_score": 0.1,
        },
        "coverage_ratio": 1.0,
        "freshness_days": 0.0,
    }
    assert "future_return_5d" not in serialized
    assert "future_max_drawdown_5d" not in serialized
    assert model_input["evidence_gaps"] == [
        "external_evidence_missing",
        "funding_evidence_missing",
        "stock_discovery_candidates_missing_or_invalid",
        "symbol_sector_evidence_missing",
    ]
    assert first["leakage_guard"] == {
        "status": "passed",
        "allowlist_version": "ai_trading_decision_model_input_allowlist_v10",
        "forbidden_paths": [],
    }
    evidence_refs = _dict(_dict(first["upstream_identity_refs"])["evidence_sources"])
    stock_refs = _dict(evidence_refs["stock_behavior"])
    for name in ("manifest", "daily"):
        source = _dict(stock_refs[name])
        assert source["status"] == "ready"
        assert source["source_date"] == "2026-08-26"
        assert source["cutoff_valid"] is True
        assert len(str(source["content_digest"])) == 64
    price_ref = _dict(evidence_refs["price_position"])
    assert price_ref["status"] == "ready"
    assert price_ref["source_window_end"] == "2026-08-26"
    assert price_ref["source_file_count"] == 61
    assert price_ref["source_identity_semantics"] == "ordered_trade_date_path_sha256_v1"
    assert price_ref["cutoff_valid"] is True
    assert price_ref["eligible_symbol_count"] == 5
    assert price_ref["ready_symbol_count"] == 5
    assert len(str(price_ref["content_digest"])) == 64
    for name in ("structure_intent", "sector_resonance"):
        source = _dict(evidence_refs[name])
        assert source["status"] == "ready"
        assert source["source_date"] == "2026-08-26"
        assert source["cutoff_valid"] is True
        assert len(str(source["content_digest"])) == 64
    warnings = _list(_dict(first["preflight"])["warnings"])
    assert warnings == model_input["evidence_gaps"]
    compact_size = len(json.dumps(first, ensure_ascii=False, separators=(",", ":")).encode())
    plan_size = Path(str(fixture["formal_plan_path"])).stat().st_size
    assert compact_size <= plan_size * 0.4


def test_all_policy_raw_symbols_are_included_in_model_eligible_universe(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    raw_plan_path = Path(str(fixture["raw_plan_path"]))
    raw_plan = json.loads(raw_plan_path.read_text(encoding="utf-8"))
    serving = raw_plan["diagnostics"]["per_trader"]["stable"]["rl_serving_summary"]
    serving["active_symbols"] = ["601012.SH", "601668.SH"]
    serving["policy_raw_target_rows"][0]["symbol"] = "601012.SH"
    serving["policy_raw_target_rows"].append(
        {
            **serving["policy_raw_target_rows"][0],
            "symbol": "601668.SH",
            "slot_index": 1,
            "rl_target_position_seat_local": 0.0,
            "rl_current_position_seat_local": 0.2,
        }
    )
    _write_json(raw_plan_path, raw_plan)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    stable = _dict(_dict(_dict(result["model_input"])["traders"])["stable"])
    assert stable["eligible_symbols"] == [
        "000001.SZ",
        "600000.SH",
        "601012.SH",
        "601668.SH",
    ]


def test_raw_cutoff_accepts_equivalent_timezone_offsets(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    path = Path(str(fixture["raw_plan_path"]))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["plan_metadata"]["decision_cutoff"] = "2026-08-26T11:50:56+00:00"
    _write_json(path, payload)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"


def test_formal_generated_at_cannot_be_backdated_by_cutoff_metadata(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    path = Path(str(fixture["formal_plan_path"]))
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["plan_metadata"]["generated_at"] = "2026-08-27T08:00:00+08:00"
    payload["plan_metadata"]["decision_cutoff"] = "2026-08-26T19:50:56+08:00"
    _write_json(path, payload)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    assert "formal_plan_decision_cutoff_date_mismatch" in _list(_dict(result["preflight"])["blockers"])


def test_compact_request_fingerprint_changes_when_raw_target_changes(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    plan_path = Path(str(fixture["raw_plan_path"]))
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    raw_rows = plan["diagnostics"]["per_trader"]["stable"]["rl_serving_summary"]["policy_raw_target_rows"]
    raw_rows[0]["rl_target_position_seat_local"] = 0.3
    _write_json(plan_path, plan)

    after = _build_request(tmp_path, fixture)

    assert before["status"] == after["status"] == "ready"
    assert before["ai_input_fingerprint"] != after["ai_input_fingerprint"]


def test_compact_request_rejects_raw_plan_when_formal_source_digest_is_stale(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    raw_plan_path = Path(str(fixture["raw_plan_path"]))
    raw_plan = json.loads(raw_plan_path.read_text(encoding="utf-8"))
    raw_plan["plan_metadata"]["source_formal_plan_sha256"] = "0" * 64
    _write_json(raw_plan_path, raw_plan)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "unavailable"
    assert "a_track_raw_formal_plan_digest_mismatch" in _list(
        _dict(result["preflight"])["blockers"]
    )


def test_stock_discovery_projects_only_rank_21_28_and_excludes_selector_and_holding(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    traders = _dict(model_input["traders"])
    stable = _dict(traders["stable"])
    stable_rows = [_dict(row) for row in _list(stable["discovery_candidates"])]
    assert [row["rank"] for row in stable_rows] == [23, 24, 25, 26, 27, 28]
    stable_symbols = [str(row["symbol"]) for row in stable_rows]
    assert "000001.SZ" not in stable_symbols
    assert "600000.SH" not in stable_symbols
    assert stable["eligible_symbols"] == [
        "000001.SZ",
        "600000.SH",
        *stable_symbols,
    ]
    assert set(_dict(stable_rows[0]["factors"])) == {
        "avg_amount_60d",
        "float_mv_billion",
        "return_20d",
        "volatility_20d",
    }
    for trader in TRADERS[1:]:
        rows = [
            _dict(row)
            for row in _list(_dict(traders[trader])["discovery_candidates"])
        ]
        assert [row["rank"] for row in rows] == [22, 23, 24, 25, 26, 27, 28]
    assert "stock_discovery_candidates_missing_or_invalid" not in _list(
        model_input["evidence_gaps"]
    )
    identity = _dict(
        _dict(result["upstream_identity_refs"])["stock_discovery_candidates"]
    )
    assert identity["status"] == "ready"
    assert len(str(identity["content_digest"])) == 64


@pytest.mark.parametrize("candidate_count", [1, 20, 21, 22, 27, 28])
def test_stock_discovery_complete_short_pool_preserves_other_seats(
    tmp_path: Path,
    candidate_count: int,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    path = tmp_path / "runtime_data/candidate_history/2026-08-26_candidate_symbols_by_trader.json"
    candidate = json.loads(path.read_text(encoding="utf-8"))
    candidate["candidate_symbols_by_trader"]["explorer"] = (
        candidate["candidate_symbols_by_trader"]["explorer"][:candidate_count]
    )
    candidate["candidate_scores_by_trader"]["explorer"] = (
        candidate["candidate_scores_by_trader"]["explorer"][:candidate_count]
    )
    _write_json(path, candidate)
    _set_fixture_mtime_before_decision_cutoff(path)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    identity = _dict(_dict(result["upstream_identity_refs"])["stock_discovery_candidates"])
    assert identity["status"] == "ready"
    model_input = _dict(result["model_input"])
    traders = _dict(model_input["traders"])
    explorer_rows = _list(_dict(traders["explorer"])["discovery_candidates"])
    assert [_dict(row)["rank"] for row in explorer_rows] == list(
        range(22, min(candidate_count, 28) + 1)
    )
    for trader, expected_count in (("stable", 6), ("trend", 7), ("opportunistic", 7)):
        assert len(_list(_dict(traders[trader])["discovery_candidates"])) == expected_count
    assert validate_ai_model_input_allowlist(model_input) == []


@pytest.mark.parametrize(
    "fault",
    [
        "row_missing",
        "middle_deleted",
        "duplicate_rank",
        "boolean_rank",
        "duplicate_symbol",
        "mismatched_symbol",
        "empty",
        "invalid_score",
    ],
)
def test_stock_discovery_malformed_short_pool_remains_unavailable(
    tmp_path: Path,
    fault: str,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    path = tmp_path / "runtime_data/candidate_history/2026-08-26_candidate_symbols_by_trader.json"
    candidate = json.loads(path.read_text(encoding="utf-8"))
    symbols = candidate["candidate_symbols_by_trader"]["explorer"][:22]
    rows = candidate["candidate_scores_by_trader"]["explorer"][:22]
    if fault == "row_missing":
        rows.pop()
    elif fault == "middle_deleted":
        symbols.pop(5)
        rows.pop(5)
    elif fault == "duplicate_rank":
        rows[-1]["rank"] = 21
    elif fault == "boolean_rank":
        rows[0]["rank"] = True
    elif fault == "duplicate_symbol":
        symbols[-1] = symbols[-2]
        rows[-1]["symbol"] = symbols[-1]
    elif fault == "mismatched_symbol":
        rows[-1]["symbol"] = rows[-2]["symbol"]
    elif fault == "empty":
        symbols.clear()
        rows.clear()
    elif fault == "invalid_score":
        rows[0]["score"] = "NaN"
    candidate["candidate_symbols_by_trader"]["explorer"] = symbols
    candidate["candidate_scores_by_trader"]["explorer"] = rows
    _write_json(path, candidate)
    _set_fixture_mtime_before_decision_cutoff(path)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    identity = _dict(_dict(result["upstream_identity_refs"])["stock_discovery_candidates"])
    assert identity["status"] == "missing_or_invalid"
    traders = _dict(_dict(result["model_input"])["traders"])
    assert all(
        not _list(_dict(trader)["discovery_candidates"])
        for trader in traders.values()
    )


@pytest.mark.parametrize("missing_factor", [None, "NaN", "Infinity"])
def test_stock_discovery_missing_factor_excludes_only_the_affected_candidate(
    tmp_path: Path,
    missing_factor: object,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    before = _build_request(tmp_path, fixture)
    path = tmp_path / "runtime_data/candidate_history/2026-08-26_candidate_symbols_by_trader.json"
    candidate = json.loads(path.read_text(encoding="utf-8"))
    affected = candidate["candidate_scores_by_trader"]["trend"][26]
    affected["factors"]["volatility_20d"] = missing_factor
    excluded_symbol = affected["symbol"]
    _write_json(path, candidate)
    _set_fixture_mtime_before_decision_cutoff(path)

    after = _build_request(tmp_path, fixture)

    assert after["status"] == "ready"
    assert before["ai_input_fingerprint"] != after["ai_input_fingerprint"]
    old_traders = _dict(_dict(before["model_input"])["traders"])
    traders = _dict(_dict(after["model_input"])["traders"])
    for trader in TRADERS:
        old_rows = _list(_dict(old_traders[trader])["discovery_candidates"])
        new_rows = _list(_dict(traders[trader])["discovery_candidates"])
        expected_rows = (
            [row for row in old_rows if _dict(row)["symbol"] != excluded_symbol]
            if trader == "trend" else old_rows
        )
        assert new_rows == expected_rows
    assert excluded_symbol not in _list(_dict(traders["trend"])["eligible_symbols"])
    identity = _dict(_dict(after["upstream_identity_refs"])["stock_discovery_candidates"])
    assert identity["status"] == "partial"
    assert identity["validation_reason"] == (
        f"candidate_history_factors_incomplete:trend:{excluded_symbol}"
    )
    assert "stock_discovery_candidate_factors_incomplete" in _list(
        _dict(after["model_input"])["evidence_gaps"]
    )
    assert validate_ai_model_input_allowlist(_dict(after["model_input"])) == []


def test_stock_discovery_missing_rank_still_rejects_the_source(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    path = tmp_path / "runtime_data/candidate_history/2026-08-26_candidate_symbols_by_trader.json"
    candidate = json.loads(path.read_text(encoding="utf-8"))
    candidate["candidate_scores_by_trader"]["trend"].pop(26)
    _write_json(path, candidate)
    _set_fixture_mtime_before_decision_cutoff(path)

    result = _build_request(tmp_path, fixture)

    traders = _dict(_dict(result["model_input"])["traders"])
    assert all(_dict(traders[trader])["discovery_candidates"] == [] for trader in TRADERS)
    identity = _dict(_dict(result["upstream_identity_refs"])["stock_discovery_candidates"])
    assert identity["status"] == "missing_or_invalid"
    assert identity["validation_reason"] == "candidate_history_rank_21_28_incomplete:trend"


def test_stock_discovery_content_changes_fingerprint_and_bad_date_falls_back(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    before = _build_request(tmp_path, fixture)
    candidate_path = (
        tmp_path
        / "runtime_data"
        / "candidate_history"
        / "2026-08-26_candidate_symbols_by_trader.json"
    )
    candidate = json.loads(candidate_path.read_text(encoding="utf-8"))
    candidate["candidate_scores_by_trader"]["stable"][22]["score"] = 999.0
    _write_json(candidate_path, candidate)
    _set_fixture_mtime_before_decision_cutoff(candidate_path)

    changed = _build_request(tmp_path, fixture)

    assert before["status"] == changed["status"] == "ready"
    assert before["ai_input_fingerprint"] != changed["ai_input_fingerprint"]

    candidate["request"]["as_of_date"] = "2026-08-25"
    _write_json(candidate_path, candidate)
    fallback = _build_request(tmp_path, fixture)
    stable = _dict(
        _dict(_dict(fallback["model_input"])["traders"])["stable"]
    )
    assert fallback["status"] == "ready"
    assert stable["discovery_candidates"] == []
    assert stable["eligible_symbols"] == ["000001.SZ", "600000.SH"]
    assert "stock_discovery_candidates_missing_or_invalid" in _list(
        _dict(fallback["preflight"])["warnings"]
    )


def test_stock_discovery_generated_after_cutoff_is_excluded(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    candidate_path = (
        tmp_path
        / "runtime_data"
        / "candidate_history"
        / "2026-08-26_candidate_symbols_by_trader.json"
    )
    _set_fixture_mtime_after_decision_cutoff(candidate_path)

    result = _build_request(tmp_path, fixture)

    stable = _dict(_dict(_dict(result["model_input"])["traders"])["stable"])
    assert stable["discovery_candidates"] == []
    identity = _dict(
        _dict(result["upstream_identity_refs"])["stock_discovery_candidates"]
    )
    assert identity["status"] == "missing_or_invalid"
    assert (
        identity["validation_reason"]
        == "candidate_history_generated_after_decision_cutoff"
    )


def test_stock_watch_evidence_only_enriches_existing_discovery_candidates(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    _write_stock_watch_fixture(
        tmp_path,
        as_of_date="2026-08-26",
        symbol="300023.SZ",
    )

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    stable = _dict(_dict(model_input["traders"])["stable"])
    rows = [_dict(row) for row in _list(stable["discovery_candidates"])]
    watched = next(row for row in rows if row["symbol"] == "300023.SZ")
    stock_watch = _dict(watched["stock_watch"])
    h5 = _dict(_dict(stock_watch["historical_probabilities"])["H5"])
    assert h5["sample_count"] == 42
    assert _dict(_dict(h5["direction"])["up"])["probability_pct"] == 57.1
    zones = _dict(stock_watch["price_zones"])
    assert zones["current_state"] == "trial_zone_touched"
    assert _dict(zones["touch"])["trial_zone_touched"] is True
    serialized = json.dumps(model_input, ensure_ascii=False, sort_keys=True)
    assert "999999.SZ" not in serialized
    assert "stock_watch_candidate_evidence_partial" in _list(
        model_input["evidence_gaps"]
    )
    identity = _dict(
        _dict(result["upstream_identity_refs"])[
            "stock_watch_candidate_evidence"
        ]
    )
    assert identity["status"] == "ready"
    assert identity["matched_symbols"] == ["300023.SZ"]


@pytest.mark.parametrize("late_name", ["report.json", "receipt.json"])
def test_stock_watch_evidence_generated_after_cutoff_is_excluded(
    tmp_path: Path,
    late_name: str,
) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    _write_stock_watch_fixture(
        tmp_path,
        as_of_date="2026-08-26",
        symbol="300023.SZ",
    )
    _set_fixture_mtime_after_decision_cutoff(
        tmp_path
        / "ai_trading"
        / "runtime"
        / "watchlist"
        / "daily"
        / "2026-08-26"
        / late_name
    )

    result = _build_request(tmp_path, fixture)

    stable = _dict(_dict(_dict(result["model_input"])["traders"])["stable"])
    watched = next(
        _dict(row)
        for row in _list(stable["discovery_candidates"])
        if _dict(row)["symbol"] == "300023.SZ"
    )
    assert "stock_watch" not in watched
    identity = _dict(
        _dict(result["upstream_identity_refs"])["stock_watch_candidate_evidence"]
    )
    assert identity["status"] == "missing_or_invalid"
    assert "stock_watch_candidate_evidence_missing_or_invalid" in _list(
        _dict(result["model_input"])["evidence_gaps"]
    )


def test_stock_watch_evidence_uses_explicit_isolated_root(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path, include_discovery_candidates=True)
    test_watch_root = tmp_path / "ai_trading" / "test" / "request" / "watchlist"
    _write_stock_watch_fixture(
        tmp_path,
        as_of_date="2026-08-26",
        symbol="300023.SZ",
        watch_root=test_watch_root,
    )

    result = _build_request(
        tmp_path,
        fixture,
        stock_watch_root=test_watch_root,
    )

    stable = _dict(_dict(_dict(result["model_input"])["traders"])["stable"])
    rows = [_dict(row) for row in _list(stable["discovery_candidates"])]
    watched = next(row for row in rows if row["symbol"] == "300023.SZ")
    assert _dict(watched["stock_watch"])["status"] == "ready"
    assert "ai_trading/test/request/watchlist" in str(
        _dict(result["source_paths"])["stock_watch_candidate_evidence"]
    )

    with pytest.raises(ValueError, match="root_outside_allowed_roots"):
        _build_request(
            tmp_path,
            fixture,
            stock_watch_root=tmp_path / "outside" / "watchlist",
        )


def test_price_position_ignores_snapshot_after_exact_as_of(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    future_date = "2026-08-27"
    _write_csv(
        tmp_path
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "daily"
        / "20260827_stock_daily.csv",
        [
            {
                "trade_date": future_date,
                "symbol": symbol,
                "open": 10.0,
                "high": 10.2,
                "low": 1.0,
                "close": 1.0,
                "pct_chg": -90.0,
                "volume": 1000.0,
                "amount": 1000.0,
            }
            for symbol in [
                "000001.SZ",
                "000002.SZ",
                "000003.SZ",
                "000004.SZ",
                "600000.SH",
            ]
        ],
    )

    after = _build_request(tmp_path, fixture)

    assert before["status"] == after["status"] == "ready"
    assert before["ai_input_fingerprint"] == after["ai_input_fingerprint"]


def test_price_position_source_content_changes_input_fingerprint(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    source_path = (
        tmp_path
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "daily"
        / "20260826_stock_daily.csv"
    )
    with source_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["pct_chg"] = "2.0"
    _write_csv(source_path, rows)

    after = _build_request(tmp_path, fixture)

    assert before["status"] == after["status"] == "ready"
    assert before["ai_input_fingerprint"] != after["ai_input_fingerprint"]
    before_ref = _dict(
        _dict(_dict(before["upstream_identity_refs"])["evidence_sources"])[
            "price_position"
        ]
    )
    after_ref = _dict(
        _dict(_dict(after["upstream_identity_refs"])["evidence_sources"])[
            "price_position"
        ]
    )
    assert before_ref["content_digest"] != after_ref["content_digest"]


def test_price_position_without_exact_date_row_becomes_gap(tmp_path: Path) -> None:
    fixture = _build_fixture(tmp_path)
    source_path = (
        tmp_path
        / "trad_data"
        / "unified"
        / "raw"
        / "stock"
        / "stock_daily"
        / "daily"
        / "20260826_stock_daily.csv"
    )
    with source_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    _write_csv(
        source_path,
        [row for row in rows if row["symbol"] != "000001.SZ"],
    )

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    assert "price_position_evidence_partial" in _list(model_input["evidence_gaps"])
    symbols = _dict(_dict(model_input["evidence"])["symbols"])
    assert "price_position" not in _dict(symbols["000001.SZ"])
    assert "price_position" in _dict(symbols["000002.SZ"])
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    price_ref = _dict(refs["price_position"])
    assert price_ref["status"] == "ready"
    assert price_ref["ready_symbol_count"] == 4


@pytest.mark.parametrize("history_gap", ["missing_row", "", "nan", "-100", "current_change"])
def test_price_position_keeps_exact_price_when_history_is_incomplete(
    tmp_path: Path,
    history_gap: str,
) -> None:
    from zservices.preflight.ai_trading_decision_shadow_service import _frozen_plan_prices

    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    source_date = "20260826" if history_gap == "current_change" else "20260825"
    source_path = (
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily"
        / "daily" / f"{source_date}_stock_daily.csv"
    )
    with source_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if history_gap == "missing_row":
        rows = [row for row in rows if row["symbol"] != "000001.SZ"]
    else:
        rows[0]["pct_chg"] = "" if history_gap == "current_change" else history_gap
    _write_csv(source_path, rows)

    result = _build_request(tmp_path, fixture)
    repeated = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    assert result["ai_input_fingerprint"] != before["ai_input_fingerprint"]
    assert result["ai_input_fingerprint"] == repeated["ai_input_fingerprint"]
    model_input = _dict(result["model_input"])
    symbols = _dict(_dict(model_input["evidence"])["symbols"])
    assert _dict(symbols["000001.SZ"])["price_position"] == {"last_close": 10.1}
    before_symbols = _dict(_dict(_dict(before["model_input"])["evidence"])["symbols"])
    assert symbols["000002.SZ"] == before_symbols["000002.SZ"]
    assert "price_position_evidence_partial" in _list(model_input["evidence_gaps"])
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    price_ref = _dict(refs["price_position"])
    assert price_ref["status"] == "ready"
    assert price_ref["ready_symbol_count"] == 4
    assert _frozen_plan_prices(compact_request=result)["000001.SZ"] == 10.1


@pytest.mark.parametrize("invalid_close", ["", "0", "-1", "nan", "inf"])
def test_price_position_rejects_invalid_exact_date_price(
    tmp_path: Path,
    invalid_close: str,
) -> None:
    from zservices.preflight.ai_trading_decision_shadow_service import _frozen_plan_prices

    fixture = _build_fixture(tmp_path)
    source_path = (
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily"
        / "daily" / "20260826_stock_daily.csv"
    )
    with source_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["close"] = invalid_close
    _write_csv(source_path, rows)

    result = _build_request(tmp_path, fixture)

    model_input = _dict(result["model_input"])
    symbols = _dict(_dict(model_input["evidence"])["symbols"])
    assert "price_position" not in _dict(symbols["000001.SZ"])
    assert "price_position_evidence_partial" in _list(model_input["evidence_gaps"])
    assert "000001.SZ" not in _frozen_plan_prices(compact_request=result)


@pytest.mark.parametrize("invalid_source", ["wrong_date", "duplicate", "missing_column"])
def test_price_position_rejects_invalid_window_source(
    tmp_path: Path,
    invalid_source: str,
) -> None:
    fixture = _build_fixture(tmp_path)
    source_path = (
        tmp_path / "trad_data" / "unified" / "raw" / "stock" / "stock_daily"
        / "daily" / "20260826_stock_daily.csv"
    )
    with source_path.open("r", encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if invalid_source == "wrong_date":
        rows[0]["trade_date"] = "2026-08-27"
    elif invalid_source == "duplicate":
        duplicate = dict(rows[0])
        rows[0]["pct_chg"] = ""
        rows.append(duplicate)
    else:
        for row in rows:
            row.pop("pct_chg")
    _write_csv(source_path, rows)

    result = _build_request(tmp_path, fixture)

    model_input = _dict(result["model_input"])
    symbols = _dict(_dict(model_input["evidence"])["symbols"])
    assert all("price_position" not in _dict(row) for row in symbols.values())
    assert "price_position_evidence_missing" in _list(model_input["evidence_gaps"])
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    assert _dict(refs["price_position"])["status"] == "invalid"


def test_compact_request_uses_latest_structure_source_not_after_cutoff(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    late_path = tmp_path / "runtime_data" / "tmp" / "structure_intent_fullscope" / "structure_intent_report_history" / "2026-08-26_late_structure_intent_report.json"
    valid_path = tmp_path / "runtime_data" / "tmp" / "structure_intent_fullscope" / "structure_intent_report_history" / "2026-08-26_fixture_structure_intent_report.json"
    late = json.loads(valid_path.read_text(encoding="utf-8"))
    late["generated_at"] = "2026-08-26T11:55:00+00:00"
    late_symbol_map = late["results"]["windows"][0]["symbol_readout_map"]
    late_symbol_map["000001.SZ"]["structure_scores"]["startup_strength"] = 0.99
    _write_json(late_path, late)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    evidence = _dict(model_input["evidence"])
    symbols = _dict(evidence["symbols"])
    stable = _dict(symbols["000001.SZ"])
    structure = _dict(stable["structure_intent"])
    assert _dict(structure["structure_scores"])["startup_strength"] == 0.6
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    structure_ref = _dict(refs["structure_intent"])
    assert structure_ref["path"].endswith("2026-08-26_fixture_structure_intent_report.json")
    assert structure_ref["cutoff_valid"] is True


def test_late_optional_sector_evidence_becomes_gap_without_blocking_request(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    sector_path = tmp_path / "runtime_data" / "sector_resonance_daily_history" / "2026-08-26_sector_resonance_daily.json"
    sector = json.loads(sector_path.read_text(encoding="utf-8"))
    sector["generated_at"] = "2026-08-26T11:55:00+00:00"
    _write_json(sector_path, sector)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    assert _dict(_dict(model_input["evidence"])["sector_resonance"]) == {}
    assert "sector_evidence_missing" in _list(model_input["evidence_gaps"])
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    sector_ref = _dict(refs["sector_resonance"])
    assert sector_ref["status"] == "late"
    assert sector_ref["cutoff_valid"] is False


def test_event_scan_due_uses_next_execution_day_across_holiday_gap(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    receipt_path = (
        tmp_path
        / "ai_trading"
        / "runtime"
        / "event-risk"
        / "scan_receipts"
        / "2026-08-20.json"
    )
    _write_json(
        receipt_path,
        {
            "schema_version": "ai_event_risk_scan_receipt_v1",
            "status": "attempted",
            "as_of_date": "2026-08-20",
        },
    )

    # The local facts are for 2026-08-26, but the fixture calendar's next
    # execution day is 2026-08-28.  A scan last attempted on 2026-08-20 is
    # six days old at as-of time and eight days old at execution time.
    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    evidence = _dict(_dict(result["model_input"])["evidence"])
    event_risk = _dict(evidence["event_risk"])
    assert event_risk["scan_due"] is True


def test_invalid_optional_stock_behavior_becomes_gap_without_blocking_request(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    manifest_path = tmp_path / "trad_data" / "unified" / "derived" / "stock_behavior" / "manifest" / "20260826_stock_behavior_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["trade_date_iso"] = "2026-08-25"
    _write_json(manifest_path, manifest)

    result = _build_request(tmp_path, fixture)

    assert result["status"] == "ready"
    model_input = _dict(result["model_input"])
    assert "stock_behavior_evidence_missing" in _list(model_input["evidence_gaps"])
    evidence_symbols = _dict(_dict(model_input["evidence"])["symbols"])
    assert all("stock_behavior" not in _dict(value) for value in evidence_symbols.values())
    refs = _dict(_dict(result["upstream_identity_refs"])["evidence_sources"])
    manifest_ref = _dict(_dict(refs["stock_behavior"])["manifest"])
    assert manifest_ref["status"] == "invalid"
    assert manifest_ref["source_date"] == "2026-08-25"


def test_compact_request_rejects_formal_raw_rows_when_source_formal_plan_changes(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    before = _build_request(tmp_path, fixture)
    formal_path = Path(str(fixture["formal_plan_path"]))
    formal = json.loads(formal_path.read_text(encoding="utf-8"))
    formal["diagnostics"]["per_trader"]["stable"]["rl_serving_summary"]["policy_raw_target_rows"][0]["rl_target_position_seat_local"] = 0.99
    _write_json(formal_path, formal)

    after = _build_request(tmp_path, fixture)

    assert before["status"] == "ready"
    assert after["status"] == "unavailable"
    assert "a_track_raw_formal_plan_digest_mismatch" in _list(
        _dict(after["preflight"])["blockers"]
    )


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
    formal_account_path = formal_account_root / "account_snapshot_history" / "2026-08-26_account_snapshot.json"
    account_payload = json.loads(Path(str(fixture["account_path"])).read_text(encoding="utf-8"))
    epoch_payload = json.loads((Path(str(fixture["account_root"])) / "account_epoch.json").read_text(encoding="utf-8"))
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
    selector_path = tmp_path / "runtime_data" / "stock_selection_history" / "2026-08-26_stock_selection_by_trader.json"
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
                "discovery_candidates": [],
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
        "evidence": {
            "as_of_date": "2026-08-26",
            "sector_resonance": {},
            "symbols": {},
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


@pytest.mark.parametrize(
    ("field", "optional"),
    [
        ("decision_context", False),
        ("market", False),
        ("execution_contract", False),
        ("stock_behavior", True),
        ("price_position", True),
    ],
)
@pytest.mark.parametrize("value_kind", ["mapping", "unknown_keys", "none", "list"])
def test_positive_allowlist_preserves_mapping_boundaries(
    tmp_path: Path, field: str, optional: bool, value_kind: str,
) -> None:
    fixture = _build_fixture(tmp_path)
    model_input = _dict(_build_request(tmp_path, fixture)["model_input"])
    container = model_input
    prefix = "model_input"
    if optional:
        symbols = _dict(_dict(model_input["evidence"])["symbols"])
        container = _dict(symbols["000001.SZ"])
        symbols["000001.SZ"] = container
        prefix = "model_input.evidence.symbols.000001.SZ"
        evidence = _dict(model_input["evidence"])
        evidence["symbols"] = symbols
        model_input["evidence"] = evidence
    original = _dict(container[field])
    expected: list[str] = []
    if value_kind == "mapping":
        container[field] = MappingProxyType(original)
    elif value_kind == "unknown_keys":
        container[field] = {**original, "zzz_unknown": 1, "aaa_unknown": 2}
        expected = [f"{prefix}.{field}.aaa_unknown", f"{prefix}.{field}.zzz_unknown"]
    else:
        container[field] = None if value_kind == "none" else []
        if not optional or value_kind == "list":
            expected = [f"{prefix}.{field}:expected_mapping"]

    assert validate_ai_model_input_allowlist(model_input) == expected


def test_positive_allowlist_rejects_evidence_outside_eligible_universe(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    request = _build_request(tmp_path, fixture)
    model_input = _dict(request["model_input"])
    evidence = _dict(model_input["evidence"])
    symbols = _dict(evidence["symbols"])
    symbols["999999.SZ"] = {"stock_behavior": {"ready": True}}
    evidence["symbols"] = symbols
    model_input["evidence"] = evidence

    violations = validate_ai_model_input_allowlist(model_input)

    assert "model_input.evidence.symbols.999999.SZ:outside_eligible_universe" in violations


def test_positive_allowlist_rejects_unknown_price_position_field(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    request = _build_request(tmp_path, fixture)
    model_input = _dict(request["model_input"])
    evidence = _dict(model_input["evidence"])
    symbols = _dict(evidence["symbols"])
    stable = _dict(symbols["000001.SZ"])
    price_position = _dict(stable["price_position"])
    price_position["future_return_5d"] = 9.9
    stable["price_position"] = price_position
    symbols["000001.SZ"] = stable
    evidence["symbols"] = symbols
    model_input["evidence"] = evidence

    violations = validate_ai_model_input_allowlist(model_input)

    assert (
        "model_input.evidence.symbols.000001.SZ.price_position.future_return_5d"
        in violations
    )


def test_funding_evidence_projects_only_exact_pit_rows(tmp_path: Path) -> None:
    path = (
        tmp_path
        / "trad_data"
        / "unified"
        / "raw"
        / "fund"
        / "flow"
        / "fund_flow_20260826.csv"
    )
    columns = [
        "ts_code",
        "trade_date",
        "net_mf_amount",
        "net_mf_vol",
        "buy_lg_amount",
        "sell_lg_amount",
        "buy_elg_amount",
        "sell_elg_amount",
        "buy_md_amount",
        "sell_md_amount",
        "buy_sm_amount",
        "sell_sm_amount",
    ]
    _write_csv(
        path,
        [
            dict(
                zip(
                    columns,
                    [
                        "000001.SZ",
                        "20260826",
                        10,
                        20,
                        8,
                        3,
                        2,
                        1,
                        4,
                        2,
                        1,
                        2,
                    ],
                    strict=True,
                )
            ),
            dict(
                zip(
                    columns,
                    [
                        "000002.SZ",
                        "20260826",
                        -2,
                        -4,
                        1,
                        2,
                        0,
                        1,
                        2,
                        2,
                        1,
                        0,
                    ],
                    strict=True,
                )
            ),
        ],
    )
    _set_fixture_mtime_before_decision_cutoff(path)

    rows, identity, gaps, _ = _load_funding_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ", "000002.SZ", "999999.SZ"},
    )

    assert gaps == ["funding_evidence_partial"]
    assert identity["status"] == "ready"
    assert identity["ready_symbol_count"] == 2
    assert rows["000001.SZ"] == {
        "trade_date": "20260826",
        "net_mf_amount": 10.0,
        "net_mf_vol": 20.0,
        "large_net_mf_amount": 6.0,
        "medium_net_mf_amount": 2.0,
        "small_net_mf_amount": -1.0,
    }


def test_symbol_sector_evidence_uses_latest_snapshot_not_after_cutoff(tmp_path: Path) -> None:
    basic_old = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260825.csv"
    basic_future = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260827.csv"
    member_old = tmp_path / "trad_data/unified/raw/sector/ths_member/ths_member_20260824.csv"
    index_old = tmp_path / "trad_data/unified/raw/sector/ths_index/ths_index_20260824.csv"
    index_future = tmp_path / "trad_data/unified/raw/sector/ths_index/ths_index_20260827.csv"
    _write_csv(basic_old, [{"ts_code": "000001.SZ", "industry": "银行"}])
    _write_csv(basic_future, [{"ts_code": "000001.SZ", "industry": "未来行业"}])
    _write_csv(
        member_old,
        [{"ts_code": "881001.TI", "con_code": "000001.SZ", "con_name": "平安银行"}],
    )
    _write_csv(index_old, [{"ts_code": "881001.TI", "name": "银行板块", "type": "I", "count": 42}])
    _write_csv(index_future, [{"ts_code": "881001.TI", "name": "未来板块", "type": "I", "count": 42}])
    for path in (basic_old, basic_future, member_old, index_old, index_future):
        _set_fixture_mtime_before_decision_cutoff(path)

    rows, identity, gaps, _ = _load_symbol_sector_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ"},
    )

    assert gaps == []
    assert identity["status"] == "ready"
    assert identity["stock_basic"]["source_date"] == "2026-08-25"
    assert identity["ths_member"]["source_date"] == "2026-08-24"
    assert identity["ths_index"]["source_date"] == "2026-08-24"
    assert rows["000001.SZ"]["industry"] == "银行"
    assert rows["000001.SZ"]["ths_membership_preview"] == [
        {"code": "881001.TI", "name": "银行板块", "type": "I"}
    ]


def test_symbol_sector_preview_excludes_broad_indices_and_balances_industry_concept(tmp_path: Path) -> None:
    basic = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260825.csv"
    member = tmp_path / "trad_data/unified/raw/sector/ths_member/ths_member_20260824.csv"
    index = tmp_path / "trad_data/unified/raw/sector/ths_index/ths_index_20260824.csv"
    _write_csv(basic, [{"ts_code": "000001.SZ", "industry": "银行"}])
    sectors = [
        ("700001.TI", "全市场", "BB", 5000),
        ("700002.TI", "风格盘", "ST", 2000),
        ("883301.TI", "上证50样本股", "N", 50),
        ("883302.TI", "上证180成份股", "N", 180),
        ("700101.TI", "大行业", "I", 1000),
        ("700102.TI", "细分行业甲", "I", 100),
        ("700103.TI", "细分行业乙", "I", 30),
        ("700104.TI", "细分行业丙", "I", 50),
        ("885101.TI", "大概念", "N", 3000),
        ("885102.TI", "主题甲", "N", 300),
        ("885103.TI", "主题乙", "N", 50),
        ("885104.TI", "主题丙", "N", 20),
    ]
    _write_csv(index, [
        {"ts_code": code, "name": name, "type": kind, "count": size}
        for code, name, kind, size in sectors
    ])
    _write_csv(member, [
        {"ts_code": code, "con_code": "000001.SZ", "con_name": "平安银行"}
        for code, _, _, _ in sectors
    ])
    for path in (basic, member, index):
        _set_fixture_mtime_before_decision_cutoff(path)

    rows, identity, gaps, _ = _load_symbol_sector_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ"},
    )

    assert gaps == []
    assert identity["status"] == "ready"
    assert rows["000001.SZ"]["ths_member_count"] == 8
    assert rows["000001.SZ"]["ths_membership_preview"] == [
        {"code": "700103.TI", "name": "细分行业乙", "type": "I"},
        {"code": "700104.TI", "name": "细分行业丙", "type": "I"},
        {"code": "700102.TI", "name": "细分行业甲", "type": "I"},
        {"code": "885104.TI", "name": "主题丙", "type": "N"},
        {"code": "885103.TI", "name": "主题乙", "type": "N"},
        {"code": "885102.TI", "name": "主题甲", "type": "N"},
    ]
    assert rows["000001.SZ"]["ths_membership_preview_truncated"] is True


def test_symbol_sector_evidence_never_uses_stock_name_as_sector_name(tmp_path: Path) -> None:
    basic = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260825.csv"
    member = tmp_path / "trad_data/unified/raw/sector/ths_member/ths_member_20260824.csv"
    _write_csv(basic, [{"ts_code": "000001.SZ", "industry": "银行"}])
    _write_csv(member, [{"ts_code": "881001.TI", "con_code": "000001.SZ", "con_name": "平安银行"}])
    for path in (basic, member):
        _set_fixture_mtime_before_decision_cutoff(path)

    rows, identity, gaps, _ = _load_symbol_sector_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ"},
    )

    assert rows["000001.SZ"]["industry"] == "银行"
    assert rows["000001.SZ"]["ths_membership_preview"] == []
    assert identity["ths_index"]["status"] == "missing"
    assert gaps == ["symbol_sector_evidence_partial"]


def test_symbol_sector_evidence_missing_index_type_keeps_industry_only(tmp_path: Path) -> None:
    basic = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260825.csv"
    member = tmp_path / "trad_data/unified/raw/sector/ths_member/ths_member_20260824.csv"
    index = tmp_path / "trad_data/unified/raw/sector/ths_index/ths_index_20260824.csv"
    _write_csv(basic, [{"ts_code": "000001.SZ", "industry": "银行"}])
    _write_csv(member, [{"ts_code": "881001.TI", "con_code": "000001.SZ", "con_name": "平安银行"}])
    _write_csv(index, [{"ts_code": "881001.TI", "name": "未分类指数"}])
    for path in (basic, member, index):
        _set_fixture_mtime_before_decision_cutoff(path)

    rows, identity, gaps, _ = _load_symbol_sector_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ"},
    )

    assert rows["000001.SZ"]["industry"] == "银行"
    assert rows["000001.SZ"]["ths_member_count"] == 0
    assert rows["000001.SZ"]["ths_membership_preview"] == []
    assert identity["status"] == "partial"
    assert gaps == ["symbol_sector_evidence_partial"]


def test_symbol_sector_evidence_rejects_index_published_after_cutoff(tmp_path: Path) -> None:
    basic = tmp_path / "trad_data/unified/raw/stock/basic/stock_basic_20260825.csv"
    member = tmp_path / "trad_data/unified/raw/sector/ths_member/ths_member_20260824.csv"
    index = tmp_path / "trad_data/unified/raw/sector/ths_index/ths_index_20260824.csv"
    _write_csv(basic, [{"ts_code": "000001.SZ", "industry": "银行"}])
    _write_csv(member, [{"ts_code": "881001.TI", "con_code": "000001.SZ", "con_name": "平安银行"}])
    _write_csv(index, [{"ts_code": "881001.TI", "name": "银行板块", "type": "I", "count": 42}])
    for path in (basic, member):
        _set_fixture_mtime_before_decision_cutoff(path)
    _set_fixture_mtime_after_decision_cutoff(index)

    rows, identity, gaps, _ = _load_symbol_sector_evidence(
        project_root=tmp_path,
        as_of_date="2026-08-26",
        decision_cutoff=datetime(2026, 8, 26, 19, 50, 56, tzinfo=timezone(timedelta(hours=8))),
        eligible_symbols={"000001.SZ"},
    )

    assert rows["000001.SZ"]["industry"] == "银行"
    assert rows["000001.SZ"]["ths_membership_preview"] == []
    assert identity["ths_index"]["cutoff_valid"] is False
    assert gaps == ["symbol_sector_evidence_partial"]


def test_positive_allowlist_rejects_unknown_funding_and_sector_fields(
    tmp_path: Path,
) -> None:
    fixture = _build_fixture(tmp_path)
    request = _build_request(tmp_path, fixture)
    model_input = _dict(request["model_input"])
    evidence = _dict(model_input["evidence"])
    symbols = _dict(evidence["symbols"])
    stable = _dict(symbols["000001.SZ"])
    stable["funding"] = {"net_mf_amount": 1.0, "future_net_mf_amount": 2.0}
    stable["sector_membership"] = {
        "industry": "银行",
        "ths_membership_preview": [{"code": "881001.TI", "name": "平安银行", "future": True}],
    }
    symbols["000001.SZ"] = stable
    evidence["symbols"] = symbols
    model_input["evidence"] = evidence

    violations = validate_ai_model_input_allowlist(model_input)

    assert "model_input.evidence.symbols.000001.SZ.funding.future_net_mf_amount" in violations
    assert (
        "model_input.evidence.symbols.000001.SZ.sector_membership.ths_membership_preview[0].future"
        in violations
    )
