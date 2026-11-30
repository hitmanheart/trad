from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from zservices.trading.trading_plan_generation_service import (
    TradingPlanGenerationConfig,
    generate_trading_plan_for_date,
)


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_list(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _as_int(value: object) -> int:
    return int(value) if isinstance(value, str | int | float) else 0


def _as_float(value: object) -> float:
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return float(value)
    return 0.0


def _write_stock_selection_snapshot(
    *,
    path: Path,
    by_trader: dict[str, tuple[list[str], list[float]]],
) -> None:
    stock_selection_by_trader: dict[str, dict[str, object]] = {}
    snapshot: dict[str, object] = {"stock_selection_by_trader": stock_selection_by_trader}
    for trader_type, (symbols, scores) in by_trader.items():
        stock_selection_by_trader[trader_type] = {
            "selected_symbols": list(symbols),
            "scores": list(scores),
        }
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")


@pytest.mark.parametrize(
    ("trend_action", "trend_target", "sell_turnover"),
    [("hold", 0.2, 1.0), ("reduce", 0.1, 0.05)],
    ids=["other-seat-holds", "other-seat-reduction-capped"],
)
def test_default_team_exit_only_sells_responsible_seat(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    trend_action: str,
    trend_target: float,
    sell_turnover: float,
) -> None:
    import pandas as pd

    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.container import Container
    from zservices.accounting.account_ledger import AccountLedger
    from zservices.trading import formal_daily_execution_service, named_seat_order_execution, trade_gate_service, trading_plan_generation_service as tpg

    monkeypatch.chdir(tmp_path)
    symbol, day = "600111.SH", "2026-11-12"
    monkeypatch.setattr(
        "zservices.trading.trading_plan_generation_service_modules."
        "trading_plan_generation_service_generate._utc_now_iso",
        lambda: "2026-11-12T10:00:00+00:00",
    )
    intentions = {"stable": ("sell", 0.0), "trend": (trend_action, trend_target)}

    def trader_signals(_snapshot: object, *, trader_type: str, **_kwargs: object) -> tuple[dict[str, dict[str, object]], dict[str, object]]:
        action, target = intentions[trader_type]
        return {
            symbol: {
                "signal_action": action, "target_position": target, "owner_trader": trader_type,
                "seat_id": trader_type, "raw_strength": 0.8, "confidence": 0.8, "has_position": True,
            }
        }, {}

    monkeypatch.setattr(trade_gate_service, "_configured_trade_gate_factory", None)
    register_di_lifecycle_services(Container())
    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(tpg, "build_trader_signals_from_stock_selection_snapshot", trader_signals)
    monkeypatch.setattr(tpg, "try_load_local_ohlcv", lambda **_: pd.DataFrame({"close": [10.0] * 80, "volume": [100_000.0] * 80}))
    monkeypatch.setattr(tpg, "try_get_exact_plan_close", lambda **_: 10.0, raising=False)
    monkeypatch.setattr(tpg, "try_get_last_close_price", lambda **_: 10.0)
    portfolio = {"cash": 6000.0, "total_value": 10_000.0, "positions": {symbol: 0.4}, "market_data": {symbol: {"close": 10.0, "last_price": 10.0}}}
    monkeypatch.setattr(tpg, "build_portfolio_snapshot", lambda **_: (portfolio, {symbol: 400.0}, {}))

    snapshot = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(path=snapshot, by_trader={seat: ([symbol], [0.9]) for seat in intentions})
    holdings = [
        {"seat_id": seat, "shares_total": 200, "purchase_lots": [{"quantity": 200, "buy_date": "2026-11-11", "cost_price": 10.0}]}
        for seat in intentions
    ]
    output = tmp_path / "reports" / "trader_plans" / day
    generate_trading_plan_for_date(
        as_of_date=day,
        trader_types=None,
        account_config={"positions": {symbol: {"shares": 400, "seat_holdings": holdings}}},
        output_dir=str(output),
        plan_inputs={"default": {"as_of_date": day, "trader_type": "default", "candidate_pool": {"stock_selection_snapshot_paths": {"runtime_history": str(snapshot)}}}},
        config=TradingPlanGenerationConfig(
            max_position_size=1.0,
            enable_local_market_data_preflight=False,
            rebalance_scheduler_mode_requested_override="off",
            market_env_evidence_override={"status": "success", "risk_level": "medium"},
        ),
        policy_config_override={
            "schema_version": 1,
            "policy_version": "tp_policy_v1",
            "risk_level_defaults": {"medium": {"target_cash_ratio": 0.0, "max_daily_turnover_buy": 1.0, "max_daily_turnover_sell": sell_turnover, "entry_delta_score": 0.07}},
            "take_profit_ladder": [],
            "idle_cash_deployment": {"enabled": False, "max_gross_exposure_by_risk": {"medium": 1.0}},
        },
    )

    plan_path = output / "trading_plan_final.json"
    plan_bytes = plan_path.read_bytes()
    plan = json.loads(plan_bytes)
    orders = formal_daily_execution_service._validate_formal_orders(plan=plan, plan_date=day)
    assert [(order["symbol"], order["seat_id"], order["action"], order["quantity"], order["policy_scope"]) for order in orders] == [
        (symbol, "stable", "sell", 200, "seat"),
    ]
    signal = next(row for row in plan["signals"] if row["symbol"] == symbol)
    assert signal["seat_sell_targets"] == {seat: target for seat, (action, target) in intentions.items() if action in {"sell", "reduce"}}

    execution_day = "2026-11-13"
    accounting = tmp_path / "runtime_data" / "accounting"
    accounting.mkdir(parents=True, exist_ok=True)
    (accounting / "account_epoch.json").write_text(
        json.dumps({"epoch_id": "team-e2e", "reset_at": "2026-11-10", "initial_capital": 10_000.0}),
        encoding="utf-8",
    )
    ledger = AccountLedger()
    ledger.append_events_atomically([
        {
            "event_id": f"seed-{seat}", "event_time": "2026-11-11T09:30:00+08:00", "type": "fill",
            "payload": {
                "symbol": symbol, "side": "buy", "quantity": 200, "price": 10.0, "fees_total": 0.0,
                "owner_trader": seat, "seat_id": seat, "policy_scope": "seat",
                "source_scope": "official_team_plan", "source_epoch_id": "team-e2e",
                "source_plan_date": "2026-11-10", "source_execution_date": "2026-11-11",
                "source_plan_sha256": "seed-plan", "source_plan_path": "seed-plan.json",
            },
        }
        for seat in intentions
    ])
    prices = pd.DataFrame(
        {"open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0, "pre_close": 10.0, "volume": 100_000.0},
        index=pd.to_datetime([day, execution_day]),
    )
    calendar = SimpleNamespace(get_trading_days=lambda *_: SimpleNamespace(trading_days=[day, execution_day]))
    data_manager = SimpleNamespace(get_stock_data=lambda *_, **__: prices)
    monkeypatch.setattr(formal_daily_execution_service, "get_calendar_service", lambda: calendar)
    monkeypatch.setattr(named_seat_order_execution, "get_local_unified_data_manager", lambda: data_manager)
    monkeypatch.setattr(named_seat_order_execution, "load_stk_limit_snapshot", lambda _: {symbol: {"up_limit": 11.0, "down_limit": 9.0}})
    monkeypatch.setattr(named_seat_order_execution, "load_suspend_snapshot", lambda _: [])
    monkeypatch.setattr("zinfra.persistence.unified_data_manager.get_local_unified_data_manager", lambda: data_manager)

    result = formal_daily_execution_service.execute_formal_plan_for_date(execution_date=execution_day)
    assert result["status"] == "ok"
    assert result["fill_count"] == 1
    fill, = [
        event["payload"] for event in ledger.load_events()
        if event["type"] == "fill" and event["payload"]["source_execution_date"] == execution_day
    ]
    assert (fill["seat_id"], fill["side"], fill["quantity"]) == ("stable", "sell", 200)
    assert fill["source_plan_sha256"] == sha256(plan_bytes).hexdigest()
    snapshot = json.loads((accounting / "account_snapshot_last.json").read_bytes())
    assert snapshot["as_of_date"] == execution_day
    position = snapshot["positions"][symbol]
    assert position["shares"] == 200
    assert [(holding["seat_id"], holding["shares_total"]) for holding in position["seat_holdings"]] == [
        ("trend", 200),
    ]


def test_load_team_phase25_verify_summary_handles_missing_reports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    cfg = TradingPlanGenerationConfig(
        offline_eval_report_path=str(tmp_path / "runtime_data/trading_plan_offline_eval_last.json"),
        offline_eval_horizon=60,
    )
    out = mod._load_team_phase25_verify_summary(
        cfg=cfg,
        per_trader_diag={"stable": {}, "trend": {}},
    )

    assert bool(out.get("facts_only")) is True
    training_sufficiency = _as_dict(out.get("training_sufficiency_summary"))
    shadow_verify = _as_dict(out.get("shadow_verify_summary"))
    offline_eval_verify = _as_dict(out.get("offline_eval_verify_summary"))
    promotion_verify = _as_dict(out.get("promotion_verify_summary"))
    business_readout = _as_dict(out.get("business_readout"))
    assert str(training_sufficiency.get("status") or "") == "report_missing"
    assert str(shadow_verify.get("status") or "") == "report_missing"
    assert str(offline_eval_verify.get("status") or "") == "report_missing"
    assert str(promotion_verify.get("status") or "") == "report_missing"
    assert str(business_readout.get("headline") or "") == "P2.5 验收仍缺最新 shadow 证据"



def test_load_team_phase25_verify_summary_combines_shadow_offline_and_promotion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service import TradingPlanGenerationConfig
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    (tmp_path / "runtime_data/tmp").mkdir(parents=True, exist_ok=True)
    (tmp_path / "runtime_data").mkdir(parents=True, exist_ok=True)

    (tmp_path / "runtime_data/tmp/rl_learning_fields_shadow_report_last.json").write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-03-08T00:00:00Z",
                "summary_by_trader": {
                    "stable": {
                        "ready_run_count": 2,
                        "blocked_run_count": 1,
                        "latest": {"symbol_count": 20, "eval_action_profile": {"episodes_total": 15}},
                        "business_acceptance_summary": {
                            "facts_only": True,
                            "stage": "shadow_target_position_only",
                            "cross_seed_check_status": "unchanged_actions",
                            "training_evidence_sufficient_for_shadow_verify": True
                        }
                    },
                    "trend": {
                        "ready_run_count": 2,
                        "blocked_run_count": 0,
                        "latest": {"symbol_count": 20, "eval_action_profile": {"episodes_total": 15}},
                        "business_acceptance_summary": {
                            "facts_only": True,
                            "stage": "shadow_sell_path_observed",
                            "cross_seed_check_status": "unchanged_actions",
                            "training_evidence_sufficient_for_shadow_verify": True
                        }
                    }
                },
                "business_acceptance_summary": {
                    "facts_only": True,
                    "traders_total": 2,
                    "traders_ready_for_min_shadow_verify": 2,
                    "traders_with_shadow_sell_path_observed": 1,
                    "traders_with_bucket_saturation_suspected": ["stable"],
                    "traders_with_bucket_saturation_suspected_count": 1,
                    "traders_missing_sell_side_evidence": ["stable"],
                    "traders_with_training_evidence_gap": [],
                    "business_readout": {
                        "facts_only": True,
                        "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
                        "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
                        "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
                        "note": "当前 shadow 验收输入配方出现 2 套，请不要把不同 observation 结果混读；疑似桶位贴边的 trader=stable；可优先评估是否进入 D1-V2 更细桶位。",
                    },
                    "by_trader": {
                        "stable": {
                            "facts_only": True,
                            "stage": "shadow_target_position_only",
                            "training_evidence_sufficient_for_shadow_verify": True,
                            "bucket_action_usage_found": True,
                            "bucket_saturation_suspected": True,
                            "bucket_configured_count": 5,
                            "bucket_distinct_bucket_count": 2,
                            "bucket_edge_rate": 1.0,
                            "bucket_action_usage_note": "动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边",
                            "business_readout": {
                                "facts_only": True,
                                "headline": "最小目标仓位闭环已跑通，但卖出证据仍不足",
                                "claim_boundary": "当前最多只能宣称已读出目标仓位意图，不能宣称已具备成熟卖出或止盈止损能力",
                                "next_focus": "继续补 shadow sell 分布与 eval 卖出执行证据",
                                "note": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306；动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边",
                            },
                        },
                        "trend": {
                            "facts_only": True,
                            "stage": "shadow_sell_path_observed",
                            "training_evidence_sufficient_for_shadow_verify": True,
                            "business_readout": {
                                "facts_only": True,
                                "headline": "已观察到卖出路径，但仍未到成熟交易员验收",
                                "claim_boundary": "当前最多只能宣称已出现 shadow+eval 卖出路径，不能等价夸大为成熟交易员验收通过",
                                "next_focus": "继续做 baseline/offline_eval 验收，确认扣费后净收益与换手解释性",
                                "note": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306",
                            },
                        },
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    offline_eval_path = tmp_path / "runtime_data/trading_plan_offline_eval_last.json"
    offline_eval_path.write_text(
        json.dumps(
            {
                "generated_at": "2026-03-08T00:10:00Z",
                "window_end": "2026-03-03",
                "results": {
                    "stable__60": {
                        "trader_type": "stable",
                        "window_end": "2026-03-03",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {"metrics": {"success": True, "total_return": 0.01}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.02}}},
                    },
                    "trend__60": {
                        "trader_type": "trend",
                        "window_end": "2026-03-03",
                        "plan_coverage_ratio": 1.0,
                        "candidate": {"metrics": {"success": True, "total_return": 0.08}},
                        "baselines": {"equal_weight": {"metrics": {"success": True, "total_return": 0.03}}},
                    },
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    (tmp_path / "runtime_data/promotion_evidence_last.json").write_text(
        json.dumps(
            {
                "generated_at": "2026-03-08T00:20:00Z",
                "inputs": {"offline_eval_window_end": "2026-03-03"},
                "recommendation": {
                    "status": "pending_review",
                    "decision": "propose_pause_and_investigate",
                    "reason": "profitability_gate_failed",
                    "blockers": ["profitability_gate_failed"],
                    "profitability_gate_status": "fail",
                    "execution_sanity_status": "ok",
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    cfg = TradingPlanGenerationConfig(
        offline_eval_report_path=str(offline_eval_path),
        offline_eval_horizon=60,
    )
    out = mod._load_team_phase25_verify_summary(
        cfg=cfg,
        per_trader_diag={
            "stable": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "5",
                    "dominant_bucket_experiment_label": "stable_b5_default",
                    "dominant_action_space_family": "bucketed_target_position",
                    "dominant_action_space_version": "v1",
                    "dominant_action_space_projection_mode": "target_position_ratio_v1",
                    "dominant_action_space_summary_line": "动作空间=目标仓位桶(v1)｜投影=target_position_ratio_v1｜档位=5｜边缘桶占比=100.0%｜平均目标仓位=65.0%",
                }
            },
            "trend": {
                "learned_fields_summary": {
                    "dominant_seat_target_bucket_count": "6",
                    "dominant_bucket_experiment_label": "trend_b6_even",
                    "dominant_action_space_family": "continuous_target_position",
                    "dominant_action_space_version": "v1",
                    "dominant_action_space_projection_mode": "target_position_ratio_v1",
                    "dominant_action_space_summary_line": "动作空间=连续目标仓位(v1)｜投影=target_position_ratio_v1｜边界贴边占比=25.0%｜平均目标仓位=42.0%｜平均调仓幅度=18.0%",
                }
            },
        },
    )

    training = _as_dict(out.get("training_sufficiency_summary"))
    offline = _as_dict(out.get("offline_eval_verify_summary"))
    promotion = _as_dict(out.get("promotion_verify_summary"))
    assert str(training.get("status") or "") == "ok"
    assert _as_int(training.get("traders_with_repeat_ready_runs")) == 2
    assert _as_int(training.get("traders_with_cross_seed_history")) == 2
    assert str(offline.get("status") or "") == "ok"
    assert _as_int(offline.get("traders_with_candidate_success")) == 2
    assert _as_int(offline.get("traders_beating_equal_weight")) == 1
    assert "stable" in _as_list(offline.get("traders_lagging_equal_weight"))
    offline_by_trader = _as_dict(offline.get("by_trader"))
    stable_offline = _as_dict(offline_by_trader.get("stable"))
    trend_offline = _as_dict(offline_by_trader.get("trend"))
    stable_readout = _as_dict(stable_offline.get("business_readout"))
    trend_readout = _as_dict(trend_offline.get("business_readout"))
    stable_snapshot = _as_dict(stable_offline.get("evidence_snapshot"))
    trend_snapshot = _as_dict(trend_offline.get("evidence_snapshot"))
    assert str((stable_readout or {}).get("headline") or "") == "稳健席位 在 60 交易日窗口内仍未跑赢 equal_weight"
    assert "delta=-1.0%" in str((stable_readout or {}).get("note") or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306" in str((stable_readout or {}).get("note") or "")
    assert "动作桶=5档（stable_b5_default）" in str((stable_readout or {}).get("note") or "")
    assert "动作空间=目标仓位桶(v1)" in str((stable_readout or {}).get("note") or "")
    assert str((trend_readout or {}).get("headline") or "") == "趋势席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "delta=5.0%" in str((trend_readout or {}).get("note") or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306" in str((trend_readout or {}).get("note") or "")
    assert "动作桶=6档（trend_b6_even）" in str((trend_readout or {}).get("note") or "")
    assert "动作空间=连续目标仓位(v1)" in str((trend_readout or {}).get("note") or "")
    assert bool((stable_snapshot or {}).get("bucket_contract_found")) is True
    assert _as_int(stable_snapshot.get("seat_target_bucket_count")) == 5
    assert str((stable_snapshot or {}).get("bucket_experiment_label") or "") == "stable_b5_default"
    assert str((stable_snapshot or {}).get("bucket_contract_summary_line") or "") == "动作桶=5档（stable_b5_default）"
    assert str((stable_snapshot or {}).get("action_space_family") or "") == "bucketed_target_position"
    assert "动作空间=目标仓位桶(v1)" in str((stable_snapshot or {}).get("action_space_summary_line") or "")
    assert bool((trend_snapshot or {}).get("bucket_contract_found")) is True
    assert _as_int(trend_snapshot.get("seat_target_bucket_count")) == 6
    assert str((trend_snapshot or {}).get("action_space_family") or "") == "continuous_target_position"
    assert "动作空间=连续目标仓位(v1)" in str((trend_snapshot or {}).get("action_space_summary_line") or "")
    assert str((trend_snapshot or {}).get("bucket_experiment_label") or "") == "trend_b6_even"
    assert str((trend_snapshot or {}).get("bucket_contract_summary_line") or "") == "动作桶=6档（trend_b6_even）"
    assert str(promotion.get("decision") or "") == "propose_pause_and_investigate"
    business_readout = _as_dict(out.get("business_readout"))
    assert str(business_readout.get("headline") or "") == "P2.5 当前已有部分业务证据，但治理链仍建议暂停排查"
    assert "不要把不同 observation 结果混读" in str(business_readout.get("note") or "")
    shadow_verify = _as_dict(out.get("shadow_verify_summary"))
    assert _as_list(shadow_verify.get("traders_with_bucket_saturation_suspected")) == ["stable"]
    assert _as_int(shadow_verify.get("traders_with_bucket_saturation_suspected_count")) == 1



def test_aggregate_team_learned_fields_summary_rolls_up_learning_counts() -> None:
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    out = mod._aggregate_team_learned_fields_summary(
        {
            "stable": {
                "reason": "ok",
                "learned_fields_summary": {
                    "hook_present": True,
                    "learning_fields_emitted_symbol_count": 2,
                    "local_intended_target_position_before_position_sizing_count": 2,
                    "local_urgency_before_rebalance_scheduler_count": 2,
                    "training_reference_count": 2,
                    "training_evidence_ready_count": 1,
                    "shadow_symbol_count": 2,
                    "optimization_lane_counts": {"algo_tune": 2},
                    "optimization_pack_id_counts": {"stable_algo_tune_v1": 2},
                    "compare_baseline_run_id_counts": {"rl_stable_baseline_001": 2},
                    "optimization_summary_line_counts": {"优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001": 2},
                    "technical_feature_snapshot_count": 2,
                    "sector_feature_snapshot_count": 1,
                    "sector_feature_snapshot_missing_count": 1,
                    "d1_sector_moneyflow_snapshot_count": 1,
                    "d1_sector_moneyflow_snapshot_missing_count": 1,
                    "d1_cyq_feature_snapshot_count": 2,
                    "d1_cyq_feature_snapshot_missing_count": 0,
                    "d1_observation_context_ready_count": 1,
                    "d1_preflight_success_count": 1,
                    "d1_preflight_blocked_count": 0,
                    "d1_preflight_reason_counts": {"ok": 1},
                    "observation_schema_version_counts": {"d1_observation_v1": 2},
                    "feature_set_id_counts": {"d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5": 2},
                    "shadow_observation_builder_id_counts": {"stable_env_v4": 2},
                    "seat_target_bucket_count_counts": {"5": 2},
                    "bucket_experiment_label_counts": {"stable_b5_default": 2},
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                    "dominant_shadow_observation_builder_id": "stable_env_v4",
                    "dominant_seat_target_bucket_count": "5",
                    "dominant_bucket_experiment_label": "stable_b5_default",
                    "dominant_optimization_lane": "algo_tune",
                    "dominant_optimization_pack_id": "stable_algo_tune_v1",
                    "dominant_compare_baseline_run_id": "rl_stable_baseline_001",
                    "dominant_optimization_summary_line": "优化类型=算法调优｜优化包=stable_algo_tune_v1｜对照基线=rl_stable_baseline_001",
                },
            },
            "trend": {
                "reason": "ok",
                "learned_fields_summary": {
                    "hook_present": True,
                    "learning_fields_emitted_symbol_count": 1,
                    "local_intended_target_position_before_position_sizing_count": 1,
                    "local_urgency_before_rebalance_scheduler_count": 1,
                    "training_reference_count": 1,
                    "training_evidence_ready_count": 1,
                    "shadow_symbol_count": 1,
                    "optimization_lane_counts": {"baseline": 1},
                    "optimization_pack_id_counts": {"baseline__trend__2026-03-17": 1},
                    "compare_baseline_run_id_counts": {"rl_trend_baseline_001": 1},
                    "optimization_summary_line_counts": {"优化类型=基线续训｜优化包=baseline__trend__2026-03-17｜对照基线=rl_trend_baseline_001": 1},
                    "technical_feature_snapshot_count": 1,
                    "sector_feature_snapshot_count": 1,
                    "sector_feature_snapshot_missing_count": 0,
                    "d1_sector_moneyflow_snapshot_count": 1,
                    "d1_sector_moneyflow_snapshot_missing_count": 0,
                    "d1_cyq_feature_snapshot_count": 0,
                    "d1_cyq_feature_snapshot_missing_count": 1,
                    "d1_observation_context_ready_count": 0,
                    "d1_preflight_success_count": 0,
                    "d1_preflight_blocked_count": 1,
                    "d1_preflight_reason_counts": {"cyq_perf_not_aligned": 1},
                    "observation_schema_version_counts": {"d1_observation_v1": 1},
                    "feature_set_id_counts": {"d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5": 1},
                    "shadow_observation_builder_id_counts": {"stable_env_v4": 1},
                    "seat_target_bucket_count_counts": {"6": 1},
                    "bucket_experiment_label_counts": {"trend_b6_even": 1},
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5",
                    "dominant_shadow_observation_builder_id": "stable_env_v4",
                    "dominant_seat_target_bucket_count": "6",
                    "dominant_bucket_experiment_label": "trend_b6_even",
                    "dominant_optimization_lane": "baseline",
                    "dominant_optimization_pack_id": "baseline__trend__2026-03-17",
                    "dominant_compare_baseline_run_id": "rl_trend_baseline_001",
                    "dominant_optimization_summary_line": "优化类型=基线续训｜优化包=baseline__trend__2026-03-17｜对照基线=rl_trend_baseline_001",
                },
            },
        }
    )

    assert bool(out.get("facts_only")) is True
    assert _as_int(out.get("traders_total")) == 2
    assert _as_int(out.get("traders_with_hook")) == 2
    assert _as_int(out.get("traders_with_learning_fields_emitted")) == 2
    assert _as_int(out.get("local_intended_target_position_before_position_sizing_count_total")) == 3
    assert _as_int(out.get("local_urgency_before_rebalance_scheduler_count_total")) == 3
    assert _as_int(out.get("training_reference_count_total")) == 3
    assert _as_int(out.get("training_evidence_ready_count_total")) == 2
    assert _as_int(out.get("shadow_symbol_count_total")) == 3
    assert _as_int(out.get("technical_feature_snapshot_count_total")) == 3
    assert _as_int(out.get("sector_feature_snapshot_count_total")) == 2
    assert _as_int(out.get("sector_feature_snapshot_missing_count_total")) == 1
    assert _as_int(out.get("d1_sector_moneyflow_snapshot_count_total")) == 2
    assert _as_int(out.get("d1_sector_moneyflow_snapshot_missing_count_total")) == 1
    assert _as_int(out.get("d1_cyq_feature_snapshot_count_total")) == 2
    assert _as_int(out.get("d1_cyq_feature_snapshot_missing_count_total")) == 1
    assert _as_int(out.get("d1_observation_context_ready_count_total")) == 1
    assert _as_int(out.get("d1_preflight_success_count_total")) == 1
    assert _as_int(out.get("d1_preflight_blocked_count_total")) == 1
    preflight_reason_counts = _as_dict(out.get("d1_preflight_reason_counts_total"))
    assert _as_int(preflight_reason_counts.get("cyq_perf_not_aligned")) == 1
    assert _as_int(out.get("traders_with_observation_contract")) == 2
    assert str(out.get("dominant_observation_schema_version") or "") == "d1_observation_v1"
    assert str(out.get("dominant_feature_set_id") or "") == "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5"
    assert str(out.get("dominant_seat_target_bucket_count") or "") == "5"
    assert str(out.get("dominant_bucket_experiment_label") or "") == "stable_b5_default"
    assert str(out.get("dominant_optimization_lane") or "") == "algo_tune"
    assert str(out.get("dominant_optimization_pack_id") or "") == "stable_algo_tune_v1"
    assert str(out.get("dominant_compare_baseline_run_id") or "") == "rl_stable_baseline_001"

    by_trader = _as_dict(out.get("by_trader"))
    stable_rollup = _as_dict(by_trader.get("stable"))
    trend_rollup = _as_dict(by_trader.get("trend"))
    assert _as_int(stable_rollup.get("local_intended_target_position_before_position_sizing_count")) == 2
    assert _as_int(trend_rollup.get("local_urgency_before_rebalance_scheduler_count")) == 1
    assert _as_int(stable_rollup.get("technical_feature_snapshot_count")) == 2
    assert _as_int(stable_rollup.get("sector_feature_snapshot_count")) == 1
    assert _as_int(stable_rollup.get("sector_feature_snapshot_missing_count")) == 1
    assert _as_int(stable_rollup.get("d1_sector_moneyflow_snapshot_count")) == 1
    assert _as_int(stable_rollup.get("d1_cyq_feature_snapshot_count")) == 2
    assert _as_int(stable_rollup.get("d1_observation_context_ready_count")) == 1
    assert _as_int(stable_rollup.get("d1_preflight_success_count")) == 1
    assert _as_int(trend_rollup.get("d1_preflight_blocked_count")) == 1
    assert str(stable_rollup.get("dominant_observation_schema_version") or "") == "d1_observation_v1"
    assert str(stable_rollup.get("dominant_seat_target_bucket_count") or "") == "5"
    assert str(trend_rollup.get("dominant_bucket_experiment_label") or "") == "trend_b6_even"
    assert str(stable_rollup.get("dominant_optimization_lane") or "") == "algo_tune"
    assert str(stable_rollup.get("dominant_compare_baseline_run_id") or "") == "rl_stable_baseline_001"
    assert "优化类型=算法调优" in str(stable_rollup.get("dominant_optimization_summary_line") or "")


def test_build_team_signals_surfaces_rl_serving_diagnostics(monkeypatch: pytest.MonkeyPatch) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    snapshot: dict[str, object] = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": ["AAA.SZ"], "scores": [0.8]},
        }
    }

    stable_signal = {
        "AAA.SZ": {
            "target_position": 0.1,
            "signal_action": "buy",
            "raw_strength": 0.7,
            "confidence": 0.82,
            "policy_entry_score": 0.84,
            "policy_entry_score_source": "trader_rl_serving_composite_v1",
            "owner_trader": "stable",
            "source_traders": ["stable"],
            "selection_score": 0.9,
            "selection_score_raw": 0.88,
            "effective_selection_score": 0.91,
            "reasoning": "rl_buy",
            "seat_action_mode": "active_buy",
            "seat_state_applied": True,
            "seat_budget_ok": True,
            "approved_buying_power": 90000.0,
            "deployable_cash": 90000.0,
            "current_position": 0.02,
            "delta_target_position": 0.08,
            "local_urgency_before_rebalance_scheduler": 0.88,
            "local_urgency_source": "rl_target_gap_v1",
            "decision_source": "trader_rl_incumbent_serving",
            "training_run_id": "rl_stable_001",
            "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
            "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
            "rl_artifact_id": "artifact-stable-001",
            "rl_signature_summary": {
                "feature_set_id": "d1_feature_v9",
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            },
        }
    }
    trend_signal = {
        "AAA.SZ": {
            "target_position": 0.08,
            "signal_action": "buy",
            "raw_strength": 0.6,
            "confidence": 0.76,
            "policy_entry_score": 0.78,
            "policy_entry_score_source": "trader_rl_serving_composite_v1",
            "owner_trader": "trend",
            "source_traders": ["trend"],
            "seat_action_mode": "active_buy",
            "seat_state_applied": True,
            "seat_budget_ok": True,
            "approved_buying_power": 60000.0,
            "deployable_cash": 60000.0,
            "current_position": 0.00,
            "delta_target_position": 0.08,
            "local_urgency_before_rebalance_scheduler": 0.84,
            "local_urgency_source": "rl_target_gap_v1",
            "decision_source": "trader_rl_incumbent_serving",
            "training_run_id": "rl_trend_001",
            "training_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
            "rl_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
            "rl_artifact_id": "artifact-trend-001",
            "rl_signature_summary": {
                "feature_set_id": "d1_feature_v9",
                "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
            },
        }
    }

    def _fake_build(snapshot, *, trader_type, **kwargs):  # noqa: ANN001
        _ = (snapshot, kwargs)
        if trader_type == "stable":
            return stable_signal, {
                "reason": "ok",
                "decision_source": "trader_rl_incumbent_serving",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": "artifact-stable-001",
                    "signature_summary": {
                        "feature_set_id": "d1_feature_v9",
                        "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                    },
                },
                "learned_fields_summary": {"hook_present": False},
            }
        return trend_signal, {
            "reason": "ok",
            "decision_source": "trader_rl_incumbent_serving",
            "rl_serving_summary": {
                "status": "ready",
                "decision_source": "trader_rl_incumbent_serving",
                "artifact_id": "artifact-trend-001",
                "signature_summary": {
                    "feature_set_id": "d1_feature_v9",
                    "observation_schema_version": "d1_observation_v10_3_raw_env_sector_facts",
                },
            },
            "learned_fields_summary": {"hook_present": False},
        }

    monkeypatch.setattr(svc, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(svc, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        svc,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: ({"stable": 1.0, "trend": 1.0}, {"mode": "equal_weight"}),
    )
    monkeypatch.setattr(
        svc,
        "redistribute_target_positions",
        lambda **kwargs: ({"AAA.SZ": 0.1}, {"allocation_mode": "redistribute"}),
    )
    monkeypatch.setattr(svc, "compute_team_contribution_summary", lambda **kwargs: {"facts_only": True})
    monkeypatch.setattr(svc, "compute_team_signal_homogeneity", lambda **kwargs: {"facts_only": True})

    signals, diag = mod._build_team_signals_from_trader_models(
        snapshot,
        as_of_date="2026-04-03",
        cfg=TradingPlanGenerationConfig(max_orders_per_trader=5),
        plan_inputs={},
        account_config=None,
    )

    assert "AAA.SZ" in signals
    assert str(signals["AAA.SZ"].get("decision_source") or "") == "trader_rl_incumbent_serving"
    assert str(signals["AAA.SZ"].get("training_run_id") or "") == "rl_stable_001"
    assert str(signals["AAA.SZ"].get("rl_artifact_id") or "") == "artifact-stable-001"
    assert str(signals["AAA.SZ"].get("rl_manifest_path") or "") == "runtime_data/training_runs/rl_stable_001/manifest.json"
    assert str(signals["AAA.SZ"].get("seat_action_mode") or "") == "active_buy"
    assert bool(signals["AAA.SZ"].get("seat_budget_ok")) is True
    aaa_signal = _as_dict(signals.get("AAA.SZ"))
    signature_summary = _as_dict(aaa_signal.get("rl_signature_summary"))
    decision_sources = _as_dict(diag.get("per_trader_decision_source"))
    artifact_ids = _as_dict(diag.get("per_trader_rl_artifact_id"))
    signature_summaries = _as_dict(diag.get("per_trader_signature_summary"))
    stable_signature = _as_dict(signature_summaries.get("stable"))
    decision_source_counts = _as_dict(diag.get("decision_source_counts"))
    assert abs(_as_float(aaa_signal.get("local_urgency_before_rebalance_scheduler")) - 0.88) < 1e-9
    assert abs(_as_float(aaa_signal.get("current_position")) - 0.02) < 1e-9
    assert abs(_as_float(aaa_signal.get("delta_target_position")) - 0.08) < 1e-9
    assert str(signature_summary.get("feature_set_id") or "") == "d1_feature_v9"
    assert str(decision_sources.get("stable") or "") == "trader_rl_incumbent_serving"
    assert str(artifact_ids.get("trend") or "") == "artifact-trend-001"
    assert str(stable_signature.get("observation_schema_version") or "") == "d1_observation_v10_3_raw_env_sector_facts"
    assert _as_int(decision_source_counts.get("trader_rl_incumbent_serving")) == 2


def test_team_fusion_keeps_rank_based_effective_score_out_of_behavior_inputs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    snapshot: dict[str, object] = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": ["BBB.SZ"], "scores": [0.8]},
        }
    }
    stable_signal = {
        "AAA.SZ": {
            "target_position": 0.10,
            "signal_action": "buy",
            "raw_strength": 1.0,
            "confidence": 1.0,
            "team_behavior_confidence": 0.93,
            "team_behavior_strength": 0.70,
            "selection_score": 0.70,
            "effective_selection_score": 1.0,
            "effective_selection_score_source": "rank_based_effective_score_v1",
            "policy_entry_score": 0.82,
            "owner_trader": "stable",
            "source_traders": ["stable"],
            "seat_action_mode": "active_buy",
            "decision_source": "trader_rl_incumbent_serving",
        }
    }
    trend_signal = {
        "BBB.SZ": {
            "target_position": 0.08,
            "signal_action": "buy",
            "raw_strength": 0.5,
            "confidence": 0.5,
            "team_behavior_confidence": 0.87,
            "team_behavior_strength": 0.60,
            "selection_score": 0.60,
            "effective_selection_score": 0.5,
            "effective_selection_score_source": "rank_based_effective_score_v1",
            "policy_entry_score": 0.76,
            "owner_trader": "trend",
            "source_traders": ["trend"],
            "seat_action_mode": "active_buy",
            "decision_source": "trader_rl_incumbent_serving",
        }
    }
    captured: dict[str, dict[str, float]] = {}

    def _fake_build(snapshot, *, trader_type, **kwargs):  # noqa: ANN001
        _ = (snapshot, kwargs)
        if trader_type == "stable":
            return stable_signal, {"reason": "ok", "rl_serving_summary": {"status": "ready"}}
        return trend_signal, {"reason": "ok", "rl_serving_summary": {"status": "ready"}}

    def _capture_redistribute(**kwargs):  # noqa: ANN001
        weights = dict(kwargs.get("weights_by_symbol") or {})
        captured["weights_by_symbol"] = dict(weights)
        total = float(sum(weights.values()))
        target = float(kwargs.get("target_exposure") or 0.0)
        return (
            {symbol: float(target * float(weight) / total) for symbol, weight in weights.items()},
            {"allocation_mode": "captured"},
        )

    monkeypatch.setattr(svc, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(svc, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(
        svc,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: ({"stable": 1.0, "trend": 1.0}, {"mode": "equal_weight"}),
    )
    monkeypatch.setattr(svc, "redistribute_target_positions", _capture_redistribute)
    monkeypatch.setattr(svc, "compute_team_contribution_summary", lambda **kwargs: {"facts_only": True})
    monkeypatch.setattr(svc, "compute_team_signal_homogeneity", lambda **kwargs: {"facts_only": True})

    signals, _diag = mod._build_team_signals_from_trader_models(
        snapshot,
        as_of_date="2026-04-03",
        cfg=TradingPlanGenerationConfig(max_orders_per_trader=2),
        plan_inputs={},
        account_config=None,
    )

    assert captured["weights_by_symbol"] == {"AAA.SZ": 0.70, "BBB.SZ": 0.60}
    aaa_signal = _as_dict(signals.get("AAA.SZ"))
    bbb_signal = _as_dict(signals.get("BBB.SZ"))
    assert abs(_as_float(aaa_signal.get("target_position")) - (0.70 / 1.30)) < 1e-9
    assert abs(_as_float(bbb_signal.get("target_position")) - (0.60 / 1.30)) < 1e-9
    assert abs(_as_float(aaa_signal.get("policy_entry_score")) - 0.93) < 1e-9
    assert abs(_as_float(bbb_signal.get("policy_entry_score")) - 0.87) < 1e-9
    assert abs(_as_float(aaa_signal.get("signal_strength")) - (0.70 / 1.30)) < 1e-9
    assert abs(_as_float(bbb_signal.get("signal_strength")) - (0.60 / 1.30)) < 1e-9


def test_team_weights_keep_all_snapshot_seats_when_one_seat_has_no_signals(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import zservices.trading.trading_plan_generation_service as svc
    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_team_signals as mod

    snapshot: dict[str, object] = {
        "stock_selection_by_trader": {
            "stable": {"selected_symbols": ["AAA.SZ"], "scores": [0.9]},
            "trend": {"selected_symbols": ["BBB.SZ"], "scores": [0.8]},
            "opportunistic": {"selected_symbols": ["CCC.SZ"], "scores": [0.7]},
            "explorer": {"selected_symbols": ["DDD.SZ"], "scores": [0.6]},
        }
    }
    captured: dict[str, list[str]] = {}

    def _fake_build(snapshot, *, trader_type, **kwargs):  # noqa: ANN001
        _ = (snapshot, kwargs)
        if trader_type != "stable":
            return {}, {
                "reason": "hold",
                "decision_source": "trader_rl_incumbent_serving",
                "rl_serving_summary": {"status": "ready"},
            }
        return {
            "AAA.SZ": {
                "target_position": 0.10,
                "signal_action": "buy",
                "raw_strength": 1.0,
                "confidence": 1.0,
                "team_behavior_strength": 1.0,
                "owner_trader": "stable",
                "source_traders": ["stable"],
                "seat_action_mode": "active_buy",
            }
        }, {
            "reason": "ok",
            "decision_source": "trader_rl_incumbent_serving",
            "rl_serving_summary": {"status": "ready"},
        }

    def _capture_weights(**kwargs):  # noqa: ANN001
        trader_types = [str(item) for item in kwargs.get("trader_types") or []]
        captured["trader_types"] = trader_types
        return {trader: 0.25 for trader in trader_types}, {
            "mode": "offline_eval_applied",
            "weights": {trader: 0.25 for trader in trader_types},
        }

    monkeypatch.setattr(svc, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(svc, "build_trader_signals_from_stock_selection_snapshot", _fake_build)
    monkeypatch.setattr(svc, "build_fixed_equal_seat_weights", _capture_weights)
    monkeypatch.setattr(
        svc,
        "redistribute_target_positions",
        lambda **kwargs: ({"AAA.SZ": 0.10}, {"allocation_mode": "captured"}),
    )
    monkeypatch.setattr(svc, "compute_team_contribution_summary", lambda **kwargs: {"facts_only": True})
    monkeypatch.setattr(svc, "compute_team_signal_homogeneity", lambda **kwargs: {"facts_only": True})

    signals, diag = mod._build_team_signals_from_trader_models(
        snapshot,
        as_of_date="2026-07-29",
        cfg=TradingPlanGenerationConfig(max_orders_per_trader=5),
        plan_inputs={},
        account_config=None,
    )

    assert captured["trader_types"] == ["explorer", "opportunistic", "stable", "trend"]
    assert set(_as_dict(_as_dict(diag.get("arbitration_weights")).get("weights"))) == {
        "stable",
        "trend",
        "opportunistic",
        "explorer",
    }
    assert "AAA.SZ" in signals


def test_summarize_training_evidence_surfaces_bucket_contract_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    from zservices.trading.trading_plan_generation_service_modules import trading_plan_generation_service_trader_signals_snapshot as mod

    manifest_path = tmp_path / "runtime_data/training_runs/rl_demo_bucket/manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(
        json.dumps(
            {
                "run_id": "rl_demo_bucket",
                "status": "completed",
                "metrics": {
                    "quality_gate": {"passed": True, "reasons": []},
                    "evidence_gate": {"passed": True},
                    "eval": {
                        "episodes": 15,
                        "episode_metrics": [{}],
                        "action_diagnostics": {
                            "bucket_action_usage": {
                                "configured_bucket_count": 6,
                                "configured_target_position_buckets": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                            }
                        },
                    },
                },
                "stages": {"stage1": {"timesteps": 128}, "stage2": {"timesteps": 64}},
                "metadata": {
                    "observation_schema_version": "d1_observation_v1",
                    "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                    "bucket_experiment_label": "trend_b6_even",
                    "seat_target_bucket_count_effective": 6,
                    "seat_target_position_buckets_effective": [0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    out = mod._summarize_training_evidence(
        symbol="000001.SZ",
        training_run_id="rl_demo_bucket",
        training_manifest_path=str(manifest_path),
        cache={},
    )

    assert isinstance(out, dict)
    assert str(out.get("bucket_experiment_label") or "") == "trend_b6_even"
    assert _as_int(out.get("seat_target_bucket_count_effective")) == 6
    assert _as_list(out.get("seat_target_position_buckets_effective")) == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert str(out.get("bucket_contract_summary_line") or "") == "动作档位=6档｜实验=trend_b6_even"


def test_default_team_plan_formal_mainline_uses_rl_incumbent_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    import importlib

    import pandas as pd

    import zservices.trading.trade_gate_service as trade_gate_service
    import zservices.trading.trading_plan_generation_service as tpg
    from bootstrap_app_services import register_di_lifecycle_services
    from zinfra.di.container import Container
    rl_mod = importlib.import_module(
        "zservices.trading.trading_plan_generation_service_modules.trading_plan_generation_service_trader_rl_serving"
    )

    df = pd.DataFrame({"close": pd.Series(range(1, 81), dtype="float64"), "volume": 1000.0})

    monkeypatch.setattr(tpg, "get_unified_data_manager", lambda: object())
    monkeypatch.setattr(trade_gate_service, "_configured_trade_gate_factory", None)
    register_di_lifecycle_services(Container())
    monkeypatch.setattr(tpg, "try_load_local_ohlcv", lambda **kwargs: df)
    monkeypatch.setattr(
        tpg,
        "build_fixed_equal_seat_weights",
        lambda **kwargs: (
            {"stable": 0.5, "trend": 0.5},
            {
                "mode": "production_equal_seat",
                "reason": "fixed_equal_seat_budget",
                "weights": {"stable": 0.5, "trend": 0.5},
                "production_budget_version": "production_equal_seat_budget_v1",
            },
        ),
    )
    def _fake_rl_serving(**kwargs):  # noqa: ANN001
        trader_type = str(kwargs.get("trader_type") or "")
        if trader_type == "stable":
            return (
                {
                    "AAA.SZ": {
                        "target_position": 0.10,
                        "signal_strength": 0.70,
                        "confidence": 0.82,
                        "policy_entry_score": 0.82,
                        "policy_entry_score_source": "trader_rl_serving_composite_v1",
                        "source_traders": ["stable"],
                        "owner_trader": "stable",
                        "seat_id": "stable",
                        "raw_strength": 0.70,
                        "selection_score": 0.90,
                        "selection_score_raw": 0.90,
                        "effective_selection_score": 0.90,
                        "rank_reason": "rl_incumbent_target_position",
                        "signal_action": "buy",
                        "sellable_shares": 0.0,
                        "locked_shares_today": 0.0,
                        "avg_cost": 0.0,
                        "has_position": False,
                        "reasoning": "stable_rl_buy",
                        "seat_action_mode": "active_buy",
                        "seat_state_applied": True,
                        "seat_budget_ok": True,
                        "approved_buying_power": 100000.0,
                        "deployable_cash": 80000.0,
                        "current_position": 0.0,
                        "delta_target_position": 0.10,
                        "local_urgency_before_rebalance_scheduler": 0.90,
                        "local_urgency_source": "rl_target_gap_v1",
                        "decision_source": "trader_rl_incumbent_serving",
                        "local_intended_target_position_before_position_sizing": 0.10,
                        "training_run_id": "rl_stable_001",
                        "training_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                        "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                        "rl_artifact_id": "artifact-stable-001",
                    }
                },
                {
                    "reason": "ok",
                    "rl_serving_summary": {
                        "status": "ready",
                        "decision_source": "trader_rl_incumbent_serving",
                        "artifact_id": "artifact-stable-001",
                    },
                    "learned_fields_summary": {
                        "hook_present": False,
                        "learning_fields_emitted_symbol_count": 0,
                        "local_intended_target_position_before_position_sizing_count": 0,
                        "local_urgency_before_rebalance_scheduler_count": 0,
                        "training_reference_count": 0,
                        "training_evidence_ready_count": 0,
                        "shadow_symbol_count": 0,
                    },
                },
            )
        return (
            {
                "BBB.SZ": {
                    "target_position": 0.08,
                    "signal_strength": 0.60,
                    "confidence": 0.76,
                    "policy_entry_score": 0.76,
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "source_traders": ["trend"],
                    "owner_trader": "trend",
                    "seat_id": "trend",
                    "raw_strength": 0.60,
                    "selection_score": 0.80,
                    "selection_score_raw": 0.80,
                    "effective_selection_score": 0.80,
                    "rank_reason": "rl_incumbent_target_position",
                    "signal_action": "buy",
                    "sellable_shares": 0.0,
                    "locked_shares_today": 0.0,
                    "avg_cost": 0.0,
                    "has_position": False,
                    "reasoning": "trend_rl_buy",
                    "seat_action_mode": "active_buy",
                    "seat_state_applied": True,
                    "seat_budget_ok": True,
                    "approved_buying_power": 100000.0,
                    "deployable_cash": 90000.0,
                    "current_position": 0.0,
                    "delta_target_position": 0.08,
                    "local_urgency_before_rebalance_scheduler": 0.86,
                    "local_urgency_source": "rl_target_gap_v1",
                    "decision_source": "trader_rl_incumbent_serving",
                    "local_intended_target_position_before_position_sizing": 0.08,
                    "training_run_id": "rl_trend_001",
                    "training_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
                    "rl_manifest_path": "runtime_data/training_runs/rl_trend_001/manifest.json",
                    "rl_artifact_id": "artifact-trend-001",
                }
            },
            {
                "reason": "ok",
                "rl_serving_summary": {
                    "status": "ready",
                    "decision_source": "trader_rl_incumbent_serving",
                    "artifact_id": "artifact-trend-001",
                },
                "learned_fields_summary": {
                    "hook_present": False,
                    "learning_fields_emitted_symbol_count": 0,
                    "local_intended_target_position_before_position_sizing_count": 0,
                    "local_urgency_before_rebalance_scheduler_count": 0,
                    "training_reference_count": 0,
                    "training_evidence_ready_count": 0,
                    "shadow_symbol_count": 0,
                },
            },
        )

    monkeypatch.setattr(rl_mod, "try_build_trader_signals_from_rl_serving", _fake_rl_serving)
    out_dir = tmp_path / "plans"
    snapshot_path = tmp_path / "stock_selection_snapshot.json"
    _write_stock_selection_snapshot(
        path=snapshot_path,
        by_trader={
            "stable": (["AAPL", "MSFT", "NVDA"], [0.9, 0.2, 0.1]),
            "trend": (["AAPL", "TSLA", "META"], [0.7, 0.8, 0.05]),
        },
    )

    plan_inputs = {
        "default": {
            "as_of_date": "2025-01-03",
            "trader_type": "default",
            "candidate_pool": {
                "stock_selection_snapshot_paths": {"runtime_history": str(snapshot_path)}
            },
        }
    }

    cfg = TradingPlanGenerationConfig(
        offline_eval_report_path=str(tmp_path / "offline_eval_missing.json"),
        offline_eval_horizon=60,
        enable_local_market_data_preflight=False,
    )
    generate_trading_plan_for_date(
        as_of_date="2025-01-03",
        trader_types=None,
        account_config=None,
        output_dir=str(out_dir),
        plan_inputs=plan_inputs,
        config=cfg,
        prefer_governed_output=False,
    )

    plan_path = out_dir / "trading_plan_final.json"
    baseline_path = out_dir / "trading_plan_baseline.json"
    assert plan_path.exists()
    assert baseline_path.exists()
    full_plan = json.loads(plan_path.read_text(encoding="utf-8"))
    baseline_plan = json.loads(baseline_path.read_text(encoding="utf-8"))
    assert (full_plan.get("plan_metadata") or {}).get("trader_type") == "default"
    assert baseline_plan == full_plan

    diag = full_plan.get("diagnostics") or {}
    trade_gate = diag.get("trade_gate")
    assert isinstance(trade_gate, dict)
    assert trade_gate.get("gate_version_id") == "gate_v0"

    assert (diag.get("arbitration_weights") or {}).get("reason") == "fixed_equal_seat_budget"
    tg = diag.get("team_gate") or {}
    assert tg.get("scope") == "default_team_only"
    assert isinstance(tg.get("weights_by_trader"), dict)
    signals = full_plan.get("signals") or []
    assert len(signals) >= 1
    first_signal = dict(signals[0])
    assert str(first_signal.get("seat_action_mode") or "") == "active_buy"
    assert bool(first_signal.get("seat_budget_ok")) is True
    assert float(first_signal.get("local_urgency_before_rebalance_scheduler") or 0.0) > 0.0
    assert str(first_signal.get("rl_manifest_path") or "").endswith("manifest.json")

    pt = _as_dict(diag.get("per_trader"))
    for tr in ("stable", "trend"):
        trd = _as_dict(pt.get(tr))
        rl_serving_summary = _as_dict(trd.get("rl_serving_summary"))
        assert str(rl_serving_summary.get("status") or "") == "ready"

    lft = diag.get("learned_fields_team_summary") if isinstance(diag.get("learned_fields_team_summary"), dict) else {}
    assert bool((lft or {}).get("facts_only")) is True
    assert int((lft or {}).get("traders_total") or 0) == 2
    assert int((lft or {}).get("traders_with_hook") or 0) == 0
    assert int((lft or {}).get("traders_with_learning_fields_emitted") or 0) == 0
    assert int((lft or {}).get("local_intended_target_position_before_position_sizing_count_total") or 0) == 0
    assert int((lft or {}).get("local_urgency_before_rebalance_scheduler_count_total") or 0) == 0
    assert int((lft or {}).get("training_reference_count_total") or 0) == 0
    assert int((lft or {}).get("training_evidence_ready_count_total") or 0) == 0
    assert int((lft or {}).get("shadow_symbol_count_total") or 0) == 0
    assert int((lft or {}).get("technical_feature_snapshot_count_total") or 0) == 0
    assert int((lft or {}).get("sector_feature_snapshot_count_total") or 0) == 0
    assert int((lft or {}).get("sector_feature_snapshot_missing_count_total") or 0) == 0
    assert str((diag.get("per_trader_decision_source") or {}).get("stable") or "") == "trader_rl_incumbent_serving"
    assert str((diag.get("per_trader_decision_source") or {}).get("trend") or "") == "trader_rl_incumbent_serving"
