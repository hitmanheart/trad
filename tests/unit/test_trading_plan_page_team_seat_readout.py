"""
文件路径：tests/unit/test_trading_plan_page_team_seat_readout.py
文件名：test_trading_plan_page_team_seat_readout.py
文件职责：验证交易计划页对团队席位预算/拥挤度 diagnostics 的人话读板转换，避免 UI 继续沿用"只看 trader 贡献就能解释最终交易"的旧口径。
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from zui.pages.trading_plan_page import (
    _build_d1_observation_contract_brief,
    _build_explicit_sell_readout,
    _build_final_plan_summary_rows,
    _build_learned_fields_verify_readout,
    _build_order_policy_scope_readout,
    _build_phase25_verify_readout,
    _build_position_sizing_reason_sheet,
    _build_reduce_readout,
    _build_seat_state_snapshot_readout,
    _build_signal_observation_brief,
    _build_signal_top_line,
    _build_single_trader_seat_state_action_readout,
    _build_team_seat_risk_readout,
    _build_team_trader_held_add_summary_line,
    _build_team_trader_held_reasoning_alert_summary_line,
    _build_team_trader_held_reasoning_comparison_rows,
    _build_team_trader_held_reasoning_comparison_summary_line,
    _build_team_trader_seat_state_action_evidence_rows,
    _build_trader_team_seat_feedback_rows,
    _humanize_executable_orders_reason,
    _humanize_explicit_sell_execution_reason,
    _sell_readout_scope_caption,
)

RL_INCUMBENT_DECISION_SOURCE = "trader_rl_incumbent_serving"
SEAT_STATE_SNAPSHOT_POLICY = "seat_state_snapshot_only_v1"
STEP_C_SELECTION_SCORES_RAW_PATH = "selection_scores_raw 只允许零行为 runtime 入参瘦身，正式 signal 留痕保留"
STEP_C_RANKED_SYMBOLS_PATH = "ranked_symbols 只读 shadow 阻断，候选顺序字段不可删除、不可迁移、不可改正式行为"
STEP_C_SELECTION_SCORES_RAW_FORBIDDEN_READS = [
    "rl_mainline_released",
    "formal_behavior_change_allowed",
    "all_rl_burden_reduction_completed",
]
STEP_C_RANKED_SYMBOLS_FORBIDDEN_READS = [
    "candidate_order_can_be_removed",
    "bounded_transfer_review_allowed",
    "formal_behavior_change_allowed",
]


def _write_json(path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _rl_serving_trader_diag(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "decision_source": RL_INCUMBENT_DECISION_SOURCE,
        "rl_serving_summary": {
            "decision_source": RL_INCUMBENT_DECISION_SOURCE,
            **summary,
        },
    }


def _position_sizing_reason_plan(
    *,
    per_trader: dict[str, Any],
    root_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        **(root_fields or {}),
        "diagnostics": {
            "position_sizing": {
                "mode_effective": "kelly_cap_only",
            },
            "per_trader": per_trader,
        },
    }


def _portfolio_context_guard(
    *,
    input_keys: list[str],
    dropped_terminal_like_keys: list[str],
) -> dict[str, Any]:
    return {
        "status": "ready",
        "policy": SEAT_STATE_SNAPSHOT_POLICY,
        "input_keys": list(input_keys),
        "kept_keys": ["seat_state_snapshot"],
        "dropped_keys": list(dropped_terminal_like_keys),
        "dropped_terminal_like_keys": list(dropped_terminal_like_keys),
    }


def _step_c_shadow_summary(
    *,
    field_under_test: str,
    local_shadow_passed: bool,
    row_contract_stable: bool,
    projection_stable: bool,
    action_counts_stable: bool,
    seat_action_mode_counts_stable: bool,
    difference_symbol_count: int,
    unexpected_difference_symbol_count: int,
    attribution_hint: str,
    shadow_ranked_symbols_source: str | None = None,
) -> dict[str, Any]:
    out = {
        "status": "ready" if local_shadow_passed else "attention",
        "field_under_test": field_under_test,
        "row_contract_stable": row_contract_stable,
        "projection_stable": projection_stable,
        "action_counts_stable": action_counts_stable,
        "seat_action_mode_counts_stable": seat_action_mode_counts_stable,
        "local_shadow_passed": local_shadow_passed,
        "difference_symbol_count": difference_symbol_count,
        "allowed_difference_symbol_count": 0,
        "unexpected_difference_symbol_count": unexpected_difference_symbol_count,
        "attribution_hint": attribution_hint,
    }
    if shadow_ranked_symbols_source:
        out["shadow_ranked_symbols_source"] = shadow_ranked_symbols_source
    return out


def test_humanize_explicit_sell_execution_reason_prefers_human_readout_for_partial_sell() -> None:
    assert _humanize_explicit_sell_execution_reason(
        reason_code="sell_only",
        missing_sell_order_count=1,
        explicit_sell_bypass_count=1,
    ) == "存在显式卖出信号，但今天只有部分真正落成卖单"


def test_humanize_executable_orders_reason_prefers_human_readout() -> None:
    assert _humanize_executable_orders_reason("sell_only") == "当天只生成了卖单"
    assert _humanize_executable_orders_reason("no_orders") == "今天未形成可执行订单"
    assert _humanize_executable_orders_reason("mystery_code") == "执行摘要=mystery_code"



def test_sell_readout_scope_caption_distinguishes_today_plan_from_window_execution() -> None:
    text = _sell_readout_scope_caption()
    assert "当天交易计划" in text
    assert "execution_sanity" in text

def test_build_order_policy_scope_readout_distinguishes_seat_vs_global() -> None:
    out = _build_order_policy_scope_readout([
        {"symbol": "000001.SZ", "policy_scope": "seat", "owner_trader": "stable"},
        {"symbol": "000002.SZ", "policy_scope": "global", "override_reason": "industry_crowding"},
        {"symbol": "000003.SZ", "policy_scope": "global", "override_reason": "industry_crowding"},
    ])
    assert isinstance(out, dict)
    assert out.get("headline") == "今天有 2 条全局覆盖订单，不能全部算席位自主动作"
    assert "seat=1" in str(out.get("summary_line") or "")
    assert "global=2" in str(out.get("summary_line") or "")
    assert "行业过于集中=2" in str(out.get("note") or "")
    assert int((out.get("override_reason_counts_human") or {}).get("行业过于集中") or 0) == 2
    assert str(out.get("override_reason_summary_line") or "") == "行业过于集中=2"


def test_build_order_policy_scope_readout_humanizes_new_trading_policy_override_reasons() -> None:
    out = _build_order_policy_scope_readout([
        {"symbol": "000001.SZ", "policy_scope": "global", "override_reason": "trading_policy_stop_loss_enforced"},
        {"symbol": "000002.SZ", "policy_scope": "global", "override_reason": "trading_policy_max_position_size_cap"},
        {"symbol": "000003.SZ", "policy_scope": "global", "override_reason": "trading_policy_hold_carry_forward_without_exit_signal"},
        {"symbol": "000004.SZ", "policy_scope": "global", "override_reason": "trading_policy_target_gross_exposure_cap"},
        {"symbol": "000005.SZ", "policy_scope": "global", "override_reason": "trading_policy_turnover_buy_budget_cap"},
        {"symbol": "000006.SZ", "policy_scope": "global", "override_reason": "trading_policy_turnover_sell_budget_cap"},
    ])
    assert isinstance(out, dict)
    human = out.get("override_reason_counts_human") or {}
    assert int(human.get("止损规则触发后，账户层下调了目标仓位") or 0) == 1
    assert int(human.get("单票仓位超过上限，账户层按上限裁剪了目标仓位") or 0) == 1
    assert int(
        human.get(
            "历史兼容产物：旧计划里曾用它表示缺少退出信号时的续持留痕；当前 canonical 新计划不再生产这类正式语义"
        )
        or 0
    ) == 1
    assert int(human.get("账户总仓位超过正式上限后，系统按总暴露硬上限裁剪了目标仓位") or 0) == 1
    assert int(human.get("今日买入预算不够，系统按买入换手上限下调了目标仓位") or 0) == 1
    assert int(human.get("今日卖出预算不够，系统按卖出换手上限放缓了减仓节奏") or 0) == 1


def test_build_final_plan_summary_rows_keeps_explicit_hold_signal_visible() -> None:
    rows = _build_final_plan_summary_rows(
        {
            "signals": [
                {
                    "symbol": "000001.SZ",
                    "owner_trader": "stable",
                    "signal_action": "hold",
                    "target_position": 0.2,
                }
            ],
            "trading_plan": {"orders": []},
        }
    )

    assert len(rows) == 1
    assert rows[0]["symbol"] == "000001.SZ"
    assert rows[0]["owner_trader"] == "stable"
    assert rows[0]["action"] == "持有"



def test_build_single_trader_seat_state_action_readout_surfaces_blocked_vs_sellable() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "stable",
        {
            "action_counts": {"buy": 0, "hold": 3, "sell": 1},
            "seat_action_mode_counts": {"blocked": 2},
            "sell_signal_symbol_count": 1,
            "seat_blocked_count": 2,
            "cash_reserve_ratio_avg": 0.3,
            "cash_reserve_ratio_max": 0.5,
            "sellable_symbol_count_max": 1,
            "locked_symbol_count_max": 1,
            "non_buy_reason_counts": {"seat_blocked": 2, "held_exit_minimal": 1},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "稳健席位"
    assert out.get("headline") == "席位限制阻断新买入 2 次"
    assert "保留现金均值=30.0%" in str(out.get("summary_line") or "")
    assert "可卖仓位最多=1" in str(out.get("summary_line") or "")
    assert "席位限制阻断新买入=2" in str(out.get("note") or "")


@pytest.mark.parametrize(
    "trader_name,expected_label",
    [
        ("stable", "稳健席位"),
        ("trend", "趋势席位"),
        ("opportunistic", "机会席位"),
        ("explorer", "探索席位"),
    ],
)
def test_build_single_trader_seat_state_action_readout_keeps_shared_reduce_contract_for_core_traders(
    trader_name: str,
    expected_label: str,
) -> None:
    out = _build_single_trader_seat_state_action_readout(
        trader_name,
        {
            "action_counts": {"buy": 0, "hold": 2, "sell": 1},
            "seat_action_mode_counts": {"held_reduce": 1, "held_keep": 1},
            "sell_signal_symbol_count": 1,
            "seat_blocked_count": 0,
            "sellable_symbol_count_max": 1,
            "non_buy_reason_counts": {"held_reduce_minimal": 1, "held_keep_minimal": 1},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == expected_label
    assert out.get("headline") == "已出现最小减仓判断 1 次"
    assert "hold=2" in str(out.get("summary_line") or "")
    assert "sell=1" in str(out.get("summary_line") or "")
    assert "可卖仓位最多=1" in str(out.get("summary_line") or "")
    assert "持仓减仓判断=1" in str(out.get("summary_line") or "")
    assert "持仓继续观察=1" in str(out.get("summary_line") or "")
    assert "已有持仓触发最小减仓判断=1" in str(out.get("note") or "")


def test_build_single_trader_seat_state_action_readout_surfaces_reduce_separately() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "stable",
        {
            "action_counts": {"buy": 0, "hold": 2, "sell": 1},
            "seat_action_mode_counts": {"held_reduce": 1, "held_keep": 1},
            "sell_signal_symbol_count": 1,
            "seat_blocked_count": 0,
            "non_buy_reason_counts": {"held_reduce_minimal": 1, "held_keep_minimal": 1},
        },
    )
    assert isinstance(out, dict)
    assert out.get("headline") == "已出现最小减仓判断 1 次"
    assert "持仓减仓判断=1" in str(out.get("summary_line") or "")
    assert "已有持仓触发最小减仓判断=1" in str(out.get("note") or "")


def test_build_learned_fields_verify_readout_surfaces_snapshot_conservative_note() -> None:
    diagnostics = {
        "learned_fields_team_summary": {
            "traders_total": 2,
            "traders_with_observation_contract": 2,
            "d1_observation_context_ready_count_total": 1,
            "dominant_observation_schema_version": "d1_observation_v1",
            "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
            "dominant_shadow_observation_builder_id": "stable_env_v4",
            "observation_schema_version_counts_total": {"d1_observation_v1": 2},
            "feature_set_id_counts_total": {
                "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5": 1,
                "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5": 1,
            },
            "by_trader": {
                "stable": {
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                    "d1_observation_context_ready_count": 1,
                },
                "trend": {
                    "dominant_observation_schema_version": "d1_observation_v1",
                    "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5",
                    "d1_observation_context_ready_count": 0,
                },
            },
        },
        "learned_fields_verify_summary": {
            "traders_total": 2,
            "traders_ready_for_min_shadow_verify": 2,
            "traders_with_shadow_sell_path_observed": 1,
            "traders_with_risk_response_observed": ["stable"],
            "traders_with_risk_response_observed_count": 1,
            "traders_with_buy_reallocation_observed": ["stable"],
            "traders_with_buy_reallocation_observed_count": 1,
            "traders_with_cash_reserve_observed": ["stable"],
            "traders_with_cash_reserve_observed_count": 1,
            "traders_with_stop_loss_adding_risk": ["stable"],
            "traders_with_stop_loss_adding_risk_count": 1,
            "traders_missing_sell_side_evidence": ["stable"],
            "traders_with_eval_sell_but_shadow_snapshot_missing": ["stable"],
            "traders_with_eval_sell_but_shadow_snapshot_missing_count": 1,
            "traders_with_bucket_saturation_suspected": ["stable"],
            "traders_with_bucket_saturation_suspected_count": 1,
            "business_readout": {
                "headline": "部分 trader 已观察到卖出路径，团队验收仍未完成",
                "claim_boundary": "当前只能按 trader 分开宣称能力，不能把少数 trader 的卖出证据外推到全队",
                "next_focus": "先补齐卖出证据缺口的 trader，再做 baseline 业务验收",
                "note": "其中 1 个 trader 已观察到 eval 卖出执行，但 latest shadow snapshot 仍未出现 sell；这更像 snapshot 口径偏保守，不能直接等价为完全不会卖。疑似桶位贴边的 trader=stable；可优先评估是否进入 D1-V2 更细桶位。",
            },
            "by_trader": {
                "stable": {
                    "stage": "shadow_target_position_only",
                        "business_readout": {
                            "headline": "最小目标仓位闭环已跑通，但卖出证据仍不足",
                            "note": "当前 learning_fields_shadow 只记录 latest snapshot，且由 env.reset() 后的空仓视角生成；shadow 未出现 sell，不等于训练期完全不会卖。动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边。止损响应=3次｜主动降仓=66.7%｜逆势加仓=33.3%｜平均降仓=70.0%。买入满足率=62.5%｜成交请求=1.0/2.0｜部分成交均值=1.0｜二次回填=1.0次｜回填金额=100.0。现金保留提示=20.0%｜目标留现=2000.0｜可动用提示=8000.0｜留现压力步数=2.0。卖出执行=2.0笔｜信号=止损=1.0/止盈=1.0｜平均已实现盈亏=-5.0%",
                        },
                    },
                "trend": {
                    "stage": "shadow_sell_path_observed",
                    "business_readout": {
                        "headline": "已观察到卖出路径，但仍未到成熟交易员验收",
                    },
                },
            },
        }
    }

    out = _build_learned_fields_verify_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("headline") == "部分 trader 已观察到卖出路径，团队验收仍未完成"
    assert "snapshot偏保守=1" in str(out.get("summary_line") or "")
    assert "风险响应=1" in str(out.get("summary_line") or "")
    assert "买入回填=1" in str(out.get("summary_line") or "")
    assert "现金留存=1" in str(out.get("summary_line") or "")
    assert "止损逆加仓=1" in str(out.get("summary_line") or "")
    assert "桶位贴边=1" in str(out.get("summary_line") or "")
    assert "schema=d1_observation_v1" in str(out.get("summary_line") or "")
    assert "feature_set=d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5" in str(out.get("summary_line") or "")
    assert "feature_set 出现 2 套" in str(out.get("note") or "")
    assert "完全不会卖" in str(out.get("note") or "")
    assert "疑似桶位贴边的 trader=stable" in str(out.get("note") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "稳健席位"
    assert "空仓视角生成" in str(rows[0]["note"] or "")
    assert "动作桶=5档" in str(rows[0]["note"] or "")
    assert "止损响应=3次" in str(rows[0]["note"] or "")
    assert "二次回填=1.0次" in str(rows[0]["note"] or "")
    assert "现金保留提示=20.0%" in str(rows[0]["note"] or "")
    assert "卖出执行=2.0笔" in str(rows[0]["note"] or "")
    assert rows[2]["trader"] == "稳健席位"
    assert rows[2]["stage"] == "d1_observation_contract"
    assert "feature_set=d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5" in str(rows[2]["headline"] or "")


def test_build_position_sizing_reason_sheet_surfaces_auto_review_and_symbol_scaling(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "weekly_governance_review_last.json",
        {
            "results": {
                "position_sizing_auto_review": {
                    "status": "ok",
                    "compare_refresh": {
                        "status": "ok",
                        "batch_summary": {
                            "reason_metrics": {
                                "window_end_max": "2026-04-03",
                            }
                        },
                    },
                    "policy": {
                        "status": "ok",
                        "mode_selected": "kelly_cap_only",
                        "reason": "mean_delta_return=0.21%；mean_delta_dd=-0.23%；selected=kelly_cap_only",
                    },
                    "promotion": {
                        "changed": False,
                        "status": "unchanged",
                        "from_mode": "kelly_cap_only",
                        "to_mode": "kelly_cap_only",
                    },
                }
            }
        },
    )

    out = _build_position_sizing_reason_sheet(
        {
            "trading_policy": {"risk_level": "medium", "target_cash_ratio": 0.2},
            "diagnostics": {
                "generation_limits": {"derived": {"target_gross_exposure_effective": 0.8}},
                "position_budget": {"total_exposure_after": 0.65, "remaining_unallocated": 0.15},
                "rebalance_scheduler": {
                    "mode_effective": "enforce",
                    "status": "success",
                    "reason": "ok",
                },
                "position_sizing": {
                    "mode_requested": "auto",
                    "mode_effective": "kelly_cap_only",
                    "apply_mode_requested": "enforce",
                    "apply_mode_effective": "enforce",
                    "status": "degraded",
                    "reason": "auto_policy_not_ready_default_kelly_cap_only",
                    "auto_mode_resolution": {
                        "status": "degraded",
                        "selected_mode_by_policy": "bayes_kelly",
                        "selected_mode_applied": "kelly_cap_only",
                        "policy_ready_for_governed_enforce": False,
                        "policy_window_end_max": "2026-04-03",
                        "policy_age_days_vs_as_of": 2,
                        "reason": "auto_policy_not_ready_default_kelly_cap_only",
                    },
                    "bayes_gate": {
                        "status": "checking",
                        "selected_mode": "bayes_kelly",
                        "reason": "missing_score_return_calibration",
                        "calibration": {
                            "ready_for_governed_enforce": False,
                            "n_samples_total": 120,
                        },
                        "posterior": {
                            "ready_for_governed_enforce": True,
                            "window_end_latest": "2026-04-03",
                        },
                    },
                    "per_symbol": {
                        "000001.SZ": {
                            "base_target_position": 0.12,
                            "kelly_cap": 0.10,
                            "posterior_scale": 0.85,
                            "posterior_shrink": 0.85,
                            "bucket_shrink": 0.9,
                            "final_target_position": 0.10,
                            "reasons": ["shrink_by_low_posterior", "cap_by_volatility"],
                        }
                    },
                },
            },
        }
    )

    assert "今天最终仓位模式：基础仓位上限" in str(out.get("headline") or "")
    assert out["decision_rows"][0]["值"] == "auto"
    assert any(row["字段"] == "本周策略结论" and row["值"] == "kelly_cap_only" for row in out["governance_rows"])
    assert any(row["字段"] == "Bayes 未通过原因" and "缺少 score->return 校准证据" in row["值"] for row in out["bayes_rows"])
    assert out["per_symbol_rows"][0]["标的"] == "000001.SZ"
    assert out["per_symbol_rows"][0]["最终目标仓位"] == "10.00%"


def test_build_position_sizing_reason_sheet_surfaces_market_regime_overlay(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    out = _build_position_sizing_reason_sheet(
        {
            "diagnostics": {
                "position_sizing": {
                    "mode_requested": "market_regime_position_overlay_v1",
                    "mode_effective": "market_regime_position_overlay_v1",
                    "apply_mode_requested": "enforce",
                    "apply_mode_effective": "enforce",
                    "status": "success",
                    "reason": "ok",
                    "position_cap_4_state_read": {
                        "bucket_4_state": "strong",
                        "cap_if_promoted": 0.30,
                        "cap_policy": "strong_equals_normal_30pct_no_auto_boost",
                        "used_for_behavior": True,
                    },
                    "market_regime_position_overlay_v1": {
                        "status": "success",
                        "bucket": "short_risk",
                        "index_symbol": "399006.SZ",
                        "source_path": "trad_data/unified/raw/index/daily/399006.SZ_daily.csv",
                        "cap": 0.20,
                        "returns": {
                            "ret_3d": -0.01,
                            "ret_10d": -0.04,
                            "ret_30d": -0.02,
                            "ret_60d": 0.01,
                        },
                        "multi_index_readonly_state": {
                            "bucket_4_state": "normal",
                            "cap_if_promoted": 0.20,
                            "cap_policy": "strong_equals_normal_30pct_no_auto_boost",
                        },
                    },
                }
            }
        }
    )

    rows = out.get("market_regime_rows") if isinstance(out.get("market_regime_rows"), list) else []
    assert rows
    assert rows[0]["字段"] == "市场四档状态"
    assert "强势" in rows[0]["值"]
    assert any(row["字段"] == "四档正式上限" and row["值"] == "30.00%" for row in rows)
    assert any(row["字段"] == "边界说明" and "不读取低置信 MarketEnv" in row["值"] for row in rows)


def test_build_position_sizing_reason_sheet_surfaces_rl_signal_reason_rows(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = _build_position_sizing_reason_sheet(
        {
            "signals": [
                {
                    "symbol": "AAA.SZ",
                    "owner_trader": "stable",
                    "seat_id": "stable",
                    "target_position": 0.10,
                    "local_intended_target_position_before_position_sizing": 0.12,
                    "current_position": 0.02,
                    "delta_target_position": 0.10,
                    "local_urgency_before_rebalance_scheduler": 0.88,
                    "local_urgency_source": "learning_intent_successor_v1",
                    "learning_intent_behavior_source": "learning_intent_successor_v1",
                    "seat_budget_ok": False,
                    "budget_block_reason": "approved_buying_power_exhausted+deployable_cash_exhausted",
                    "seat_action_mode": "blocked",
                    "decision_source": "trader_rl_incumbent_serving",
                    "rl_artifact_id": "artifact-stable-001",
                    "rl_manifest_path": "runtime_data/training_runs/rl_stable_001/manifest.json",
                    "policy_entry_score_source": "trader_rl_serving_composite_v1",
                    "rl_signature_summary": {"feature_set_id": "d1_feature_v9"},
                }
            ],
            "diagnostics": {
                "position_sizing": {
                    "mode_effective": "kelly_cap_only",
                }
            },
        }
    )

    assert str(out.get("rl_signal_summary_line") or "") == "学习意图信号=1 条｜预算受阻=1 条"
    rows = out.get("rl_signal_rows") if isinstance(out.get("rl_signal_rows"), list) else []
    assert len(rows) == 1
    assert rows[0]["标的"] == "AAA.SZ"
    assert rows[0]["席位"] == "稳健席位"
    assert rows[0]["当前仓位"] == "2.00%"
    assert rows[0]["学习意图仓位"] == "12.00%"
    assert rows[0]["意图来源"] == "候选学习意图v1（仅隔离对照）"
    assert rows[0]["意图缺口"] == "10.00%"
    assert rows[0]["推进速度"] == "88.00%｜候选学习意图v1（仅隔离对照）"
    assert rows[0]["预算状态"] == "受阻｜席位可买资金已耗尽；可动用现金已耗尽"
    assert rows[0]["模型工件"] == "artifact-stable-001"
    assert rows[0]["分数来源"] == "trader_rl_serving_composite_v1"


def test_build_position_sizing_reason_sheet_surfaces_portfolio_context_guard_readout(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = _build_position_sizing_reason_sheet(
        _position_sizing_reason_plan(
            per_trader={
                "stable": _rl_serving_trader_diag(
                    {
                        "portfolio_context_guard": _portfolio_context_guard(
                            input_keys=["seat_state_snapshot", "team_gate", "promotion_evidence"],
                            dropped_terminal_like_keys=["team_gate", "promotion_evidence"],
                        ),
                    }
                ),
                "trend": _rl_serving_trader_diag(
                    {
                        "portfolio_context_guard": _portfolio_context_guard(
                            input_keys=["seat_state_snapshot", "capital_scale_hint"],
                            dropped_terminal_like_keys=["capital_scale_hint"],
                        ),
                    }
                ),
            }
        )
    )

    guard = out.get("portfolio_context_guard") if isinstance(out.get("portfolio_context_guard"), dict) else {}
    assert "已核对 2 个 RL 席位输入护栏" in str(guard.get("summary_line") or "")
    assert "统一保留=seat_state_snapshot" in str(guard.get("summary_line") or "")
    assert "本次共挡掉 3 个终局类字段" in str(guard.get("summary_line") or "")
    assert "只该看席位快照" in str(guard.get("note") or "")
    rows = guard.get("rows") if isinstance(guard.get("rows"), list) else []
    assert rows[0]["席位"] == "稳健席位"
    assert rows[0]["护栏策略"] == "seat_state_snapshot_only_v1"
    assert rows[0]["保留输入"] == "seat_state_snapshot"
    assert rows[0]["挡掉终局类字段"] == "team_gate、promotion_evidence"
    assert rows[1]["席位"] == "趋势席位"
    assert rows[1]["挡掉终局类字段"] == "capital_scale_hint"


def test_build_position_sizing_reason_sheet_surfaces_step_c_shadow_readout(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    out = _build_position_sizing_reason_sheet(
        _position_sizing_reason_plan(
            root_fields={
                "rl_step_c_next_apply_candidate": {
                    "field": "selection_scores_raw",
                    "path_human_read": STEP_C_SELECTION_SCORES_RAW_PATH,
                    "must_not_read_as": STEP_C_SELECTION_SCORES_RAW_FORBIDDEN_READS,
                },
                "responsibility_layers_completion_overview": {
                    "step_c_field_matrix": {
                        "final_status_summary": {
                            "ranked_symbols": {
                                "human_read": STEP_C_RANKED_SYMBOLS_PATH,
                                "must_not_read_as": STEP_C_RANKED_SYMBOLS_FORBIDDEN_READS,
                            },
                        },
                    },
                },
            },
            per_trader={
                "stable": _rl_serving_trader_diag(
                    {
                        "step_c_shadow_summary": _step_c_shadow_summary(
                            field_under_test="selection_scores_raw",
                            local_shadow_passed=True,
                            row_contract_stable=True,
                            projection_stable=True,
                            action_counts_stable=True,
                            seat_action_mode_counts_stable=True,
                            difference_symbol_count=0,
                            unexpected_difference_symbol_count=0,
                            attribution_hint="selection_scores_raw_only_affects_diagnostics",
                        ),
                    }
                ),
                "trend": _rl_serving_trader_diag(
                    {
                        "step_c_shadow_summary": _step_c_shadow_summary(
                            field_under_test="ranked_symbols",
                            local_shadow_passed=False,
                            row_contract_stable=False,
                            projection_stable=False,
                            action_counts_stable=True,
                            seat_action_mode_counts_stable=False,
                            difference_symbol_count=2,
                            unexpected_difference_symbol_count=2,
                            shadow_ranked_symbols_source="effective_scores_then_selection_scores_raw_then_symbol",
                            attribution_hint="ranked_symbols_shadow_difference_requires_projection_review",
                        ),
                    }
                ),
            },
        )
    )

    shadow = out.get("step_c_shadow_readout") if isinstance(out.get("step_c_shadow_readout"), dict) else {}
    assert "已核对 2 个 RL 席位的 Step C 局部 shadow" in str(shadow.get("summary_line") or "")
    assert "通过=1" in str(shadow.get("summary_line") or "")
    assert "字段=ranked_symbols、selection_scores_raw" in str(shadow.get("summary_line") or "")
    assert "不是比谁更赚钱" in str(shadow.get("note") or "")
    assert "不代表允许删除 RL 输入或改变订单仓位" in str(shadow.get("note") or "")
    rows = shadow.get("rows") if isinstance(shadow.get("rows"), list) else []
    assert rows[0]["席位"] == "稳健席位"
    assert rows[0]["测试字段"] == "selection_scores_raw"
    assert rows[0]["结果"] == "通过"
    assert rows[0]["骨架稳定"] == "是"
    assert rows[0]["投影稳定"] == "是"
    assert rows[0]["归因提示"] == "原始分数只影响说明字段，没有带坏正式骨架"
    assert rows[0]["路径读法"] == STEP_C_SELECTION_SCORES_RAW_PATH
    assert "rl_mainline_released" in str(rows[0]["禁止误读"] or "")
    assert rows[1]["席位"] == "趋势席位"
    assert rows[1]["测试字段"] == "ranked_symbols"
    assert rows[1]["结果"] == "关注"
    assert rows[1]["骨架稳定"] == "否"
    assert rows[1]["投影稳定"] == "否"
    assert "异常差异=2" in str(rows[1]["差异摘要"] or "")
    assert "替代顺序=effective_scores_then_selection_scores_raw_then_symbol" in str(rows[1]["差异摘要"] or "")
    assert rows[1]["归因提示"] == "候选顺序替代后投影异常，需要继续复核"
    assert rows[1]["路径读法"] == STEP_C_RANKED_SYMBOLS_PATH
    assert "candidate_order_can_be_removed" in str(rows[1]["禁止误读"] or "")


def test_build_d1_observation_contract_brief_surfaces_schema_and_mixed_feature_sets() -> None:
    out = _build_d1_observation_contract_brief(
        {
            "learned_fields_team_summary": {
                "traders_total": 2,
                "traders_with_observation_contract": 2,
                "d1_observation_context_ready_count_total": 1,
                "dominant_observation_schema_version": "d1_observation_v1",
                "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "dominant_shadow_observation_builder_id": "stable_env_v4",
                "dominant_seat_target_bucket_count": "5",
                "dominant_bucket_experiment_label": "stable_b5_default",
                "observation_schema_version_counts_total": {"d1_observation_v1": 2},
                "feature_set_id_counts_total": {
                    "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5": 1,
                    "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5": 1,
                },
                "seat_target_bucket_count_counts_total": {"5": 1, "6": 1},
                "bucket_experiment_label_counts_total": {"stable_b5_default": 1, "trend_b6_even": 1},
                "by_trader": {
                    "stable": {
                        "dominant_observation_schema_version": "d1_observation_v1",
                        "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                        "dominant_seat_target_bucket_count": "5",
                        "dominant_bucket_experiment_label": "stable_b5_default",
                        "d1_observation_context_ready_count": 1,
                    },
                    "trend": {
                        "dominant_observation_schema_version": "d1_observation_v1",
                        "dominant_feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5",
                        "dominant_seat_target_bucket_count": "6",
                        "dominant_bucket_experiment_label": "trend_b6_even",
                        "d1_observation_context_ready_count": 0,
                    },
                },
            }
        }
    )
    assert isinstance(out, dict)
    assert out.get("headline") == "D1 输入配方已进入 1 只候选的正式 observation"
    assert "schema=d1_observation_v1" in str(out.get("summary_line") or "")
    assert "动作桶=5档" in str(out.get("summary_line") or "")
    assert "实验=stable_b5_default" in str(out.get("summary_line") or "")
    assert "trader覆盖=2/2" in str(out.get("summary_line") or "")
    assert "feature_set 出现 2 套" in str(out.get("note") or "")
    assert "动作桶出现 2 套" in str(out.get("note") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "稳健席位"
    assert "动作桶=5档" in str(rows[0]["headline"] or "")
    assert "实验=stable_b5_default" in str(rows[0]["headline"] or "")



def test_build_phase25_verify_readout_surfaces_explorer_profitability_row() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
                "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
                "next_focus": "继续补 preferred horizon 下的收益对照",
                "note": "当前 shadow 验收输入配方出现 2 套，请不要把不同 observation 结果混读",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "ok",
                "traders_total": 4,
                "traders_beating_equal_weight": 1,
                "by_trader": {
                    "explorer": {
                        "decision": "pass",
                        "evidence_snapshot": {
                            "sharpe_ratio": 1.25,
                            "win_rate": 0.60,
                            "profit_factor": 1.70,
                            "delta_vs_equal_weight": 0.05,
                        },
                        "business_readout": {
                            "headline": "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=7.0%；equal_weight=2.0%；delta=5.0%；输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306",
                        }
                    },
                    "stable": {
                        "business_readout": {
                            "headline": "稳健席位 在 60 交易日窗口内仍未跑赢 equal_weight",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=1.0%；equal_weight=3.0%；delta=-2.0%；输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306；动作桶=5档（stable_b5_default）",
                        }
                    },
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("headline") == "P2.5 当前已有学习证据，但赚钱性仍未证明不回退"
    assert out.get("claim_boundary") == "当前不能宣称 RL 已在业务上证明更赚钱"
    assert out.get("next_focus") == "继续补 preferred horizon 下的收益对照"
    assert "跑赢基准=1/4" in str(out.get("summary_line") or "")
    assert "领先指标=探索席位 sharpe=1.25 win_rate=60.0% profit_factor=1.70" in str(out.get("summary_line") or "")
    assert "不要把不同 observation 结果混读" in str(out.get("summary_line") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "稳健席位"
    assert rows[1]["trader"] == "探索席位"
    assert "动作桶=5档（stable_b5_default）" in str(rows[0]["note"] or "")
    assert rows[1]["headline"] == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "delta=5.0%" in str(rows[1]["note"] or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306" in str(rows[1]["note"] or "")


def test_build_phase25_verify_readout_surfaces_explorer_c2_pass_note() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
                "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
                "next_focus": "继续补 preferred horizon 下的收益对照",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "ok",
                "traders_total": 4,
                "traders_beating_equal_weight": 1,
                "by_trader": {
                    "explorer": {
                        "decision": "pass",
                        "business_readout": {
                            "headline": "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=7.0%；equal_weight=2.0%；delta=5.0%；C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%；C2结论=可进入最小 held_add 实验",
                        }
                    }
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("claim_boundary") == "当前不能宣称 RL 已在业务上证明更赚钱"
    assert out.get("next_focus") == "继续补 preferred horizon 下的收益对照"
    assert "跑赢基准=1/4" in str(out.get("summary_line") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in str(rows[0]["note"] or "")
    assert "C2结论=可进入最小 held_add 实验" in str(rows[0]["note"] or "")


def test_build_team_seat_risk_readout_from_full_diagnostics() -> None:
    diagnostics = {
        "team_account_exposure": {
            "status": "success",
            "same_symbol": {
                "multi_seat_symbol_count": 2,
                "multi_seat_symbols": ["000001.SZ", "000002.SZ"],
            },
            "industry_exposure": {"crowded": ["银行", "科技"]},
            "theme_exposure": {"crowded": ["THS_A"]},
            "summary": {
                "same_symbol_multi_seat_count": 2,
                "crowded_industry_count": 2,
                "crowded_theme_count": 1,
            },
        },
        "team_seat_budget": {
            "status": "success",
            "evidence_source_summary": {
                "seat_ledger_status": "missing",
                "account_exposure_status": "ok",
                "performance_evidence_status": "ok",
                "risk_hard_limits_status": "unknown",
            },
            "global_budget": {
                "legacy_unassigned_symbol_count": 1,
                "shared_symbol_count": 2,
            },
            "seats": {
                "stable": {"status": "active", "constraints_applied": ["industry_crowding"]},
                "trend": {"status": "limited", "constraints_applied": ["same_symbol_multi_seat_crowding"]},
                "explorer": {"status": "frozen", "constraints_applied": ["no_owned_signals_today"]},
            },
        },
    }

    out = _build_team_seat_risk_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("same_symbol_count") == 2
    assert out.get("crowded_industry_count") == 2
    assert out.get("crowded_theme_count") == 1
    assert out.get("limited_count") == 1
    assert out.get("frozen_count") == 1
    assert out.get("legacy_unassigned_symbol_count") == 1
    assert out.get("same_symbol_preview") == ["000001.SZ", "000002.SZ"]
    assert out.get("limited_preview") == ["趋势席位（受限）"]
    assert out.get("frozen_preview") == ["探索席位（冻结）"]
    top = out.get("top_constraints")
    assert isinstance(top, list)
    reasons = [str(x.get("reason") or "") for x in top if isinstance(x, dict)]
    assert "行业过于集中" in reasons
    assert "同一只股票被多个席位同时盯上" in reasons
    assert "今天没有新的自有信号" in reasons
    assert out.get("evidence_status_line") == "席位账本=缺失；总账户拥挤证据=已加载；历史表现证据=已加载；硬风控状态=未知"


def test_build_team_seat_risk_readout_supports_summary_only_payload() -> None:
    diagnostics = {
        "team_account_exposure_summary": {
            "same_symbol_multi_seat_count": 1,
            "same_symbol_multi_seat_preview": ["000003.SZ"],
            "crowded_industry_count": 1,
            "crowded_industry_preview": ["消费"],
            "crowded_theme_count": 0,
        },
        "team_seat_budget_summary": {
            "seat_count": 4,
            "active_seat_count": 2,
            "limited_seat_count": 1,
            "frozen_seat_count": 1,
            "limited_seats_preview": ["trend"],
            "frozen_seats_preview": ["opportunistic"],
            "legacy_unassigned_symbol_count": 2,
            "evidence_source_summary": {
                "seat_ledger_status": "missing",
                "account_exposure_status": "ok",
                "performance_evidence_status": "ok",
                "risk_hard_limits_status": "unknown",
            },
            "top_constraints": [
                {"reason": "industry_crowding", "seat_count": 1},
                {"reason": "theme_crowding", "seat_count": 1},
            ],
        },
    }

    out = _build_team_seat_risk_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("same_symbol_count") == 1
    assert out.get("crowded_industry_preview") == ["消费"]
    assert out.get("limited_preview") == ["趋势席位（受限）"]
    assert out.get("frozen_preview") == ["机会席位（冻结）"]
    assert out.get("legacy_unassigned_symbol_count") == 2
    assert out.get("evidence_status_line") == "席位账本=缺失；总账户拥挤证据=已加载；历史表现证据=已加载；硬风控状态=未知"
    top = out.get("top_constraints")
    assert top == [
        {"reason": "行业过于集中", "seat_count": 1},
        {"reason": "题材过于集中", "seat_count": 1},
    ]



def test_build_trader_team_seat_feedback_rows_from_per_trader_feedback() -> None:
    diagnostics = {
        "per_trader": {
            "stable": {
                "team_seat_budget_feedback": {
                    "facts_only": True,
                    "seat_id": "stable",
                    "status": "active",
                    "constraints_applied": [],
                    "deployable_cash": 12345.67,
                    "current_position_count": 2,
                    "performance_evidence_status": "ok",
                    "performance_available_horizons": [5, 20],
                    "evidence_source_summary": {
                        "seat_ledger_status": "ok",
                        "account_exposure_status": "success",
                        "performance_evidence_status": "ok",
                        "risk_hard_limits_status": "unknown",
                    },
                }
            },
            "trend": {
                "team_seat_budget_feedback": {
                    "facts_only": True,
                    "seat_id": "trend",
                    "status": "limited",
                    "constraints_applied": ["industry_crowding", "same_symbol_multi_seat_crowding"],
                    "deployable_cash": 2000.0,
                    "current_position_count": 1,
                    "performance_evidence_status": "missing",
                    "performance_available_horizons": [],
                    "evidence_source_summary": {
                        "seat_ledger_status": "missing",
                        "account_exposure_status": "ok",
                        "performance_evidence_status": "missing",
                        "risk_hard_limits_status": "unknown",
                    },
                }
            },
        }
    }

    rows = _build_trader_team_seat_feedback_rows(diagnostics)
    assert isinstance(rows, list)
    assert len(rows) == 2
    assert rows[0] == {
        "trader": "稳健席位",
        "status": "正常",
        "constraints": "无明显限制",
        "deployable_cash": "12,345.67",
        "positions": 2,
        "performance": "已加载（5/20日）",
        "evidence": "席位账本=已加载；总账户拥挤证据=已加载；历史表现证据=已加载；硬风控状态=未知",
    }
    assert rows[1]["trader"] == "趋势席位"
    assert rows[1]["status"] == "受限"
    assert rows[1]["constraints"] == "行业过于集中；同一只股票被多个席位同时盯上"
    assert rows[1]["performance"] == "缺失"


def test_build_explicit_sell_readout_summarizes_owner_reason_and_execution() -> None:
    signals = [
        {
            "symbol": "000001.SZ",
            "signal_action": "sell",
            "target_position": 0.0,
            "owner_trader": "stable",
            "seat_id": "stable",
            "rank_reason": "team_force_sell(owner_sell_signal_preserved)",
            "reasoning": "held_exit_minimal(trend_ok=False,low_vol=True)",
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260311",
            },
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "sell_only"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000001.SZ": {
                        "local_urgency_source": "explicit_sell_bypass",
                    }
                }
            },
        }
    }
    orders = [
        {"symbol": "000001.SZ", "action": "sell", "owner_trader": "stable"},
    ]

    out = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=orders)
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "显式卖出 1 条；已落卖单 1 条；直通清仓 1 条；原因=显式卖出已真正落成卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
    )
    assert out.get("with_order_count") == 1
    assert out.get("no_order_count") == 0
    assert out.get("bypass_count") == 1
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows == [
        {
            "symbol": "000001.SZ",
            "trader": "稳健席位",
            "plan_action": "清仓卖出",
            "reason": "持仓趋势/波动转弱，触发最小清仓",
            "execution": "已生成卖单",
            "scheduler": "显式清仓直通，不做日内分批",
            "输入配方": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311",
        }
    ]



def test_build_explicit_sell_readout_marks_missing_order_with_human_reason() -> None:
    signals = [
        {
            "symbol": "000002.SZ",
            "signal_action": "sell",
            "target_position": 0.0,
            "owner_trader": "trend",
            "seat_id": "trend",
            "rank_reason": "team_force_sell(owner_sell_signal_preserved)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "no_orders"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000002.SZ": {
                        "local_urgency_source": "static_urgency_v1_baseline",
                    }
                }
            },
        }
    }

    out = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "趋势席位"
    assert rows[0]["reason"] == "团队层保留了席位显式清仓意图"
    assert rows[0]["execution"] == "今天未生成卖单"
    assert rows[0]["scheduler"] == "按调度推进（static_urgency_v1_baseline）"
    assert rows[0]["未落原因"] == "今天仍按日内分批推进，今天可能因 A 股一手凑整未落单"





def test_build_explicit_sell_readout_marks_missing_price_with_human_reason() -> None:
    signals = [
        {
            "symbol": "000003.SZ",
            "signal_action": "sell",
            "target_position": 0.0,
            "owner_trader": "stable",
            "seat_id": "stable",
            "reasoning": "held_exit_minimal(trend_ok=False,low_vol=True)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "no_orders_missing_price"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000003.SZ": {
                        "local_urgency_source": "explicit_sell_bypass",
                    }
                }
            },
        }
    }

    out = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；直通清仓 1 条；原因=缺少价格，今天无法生成卖单"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["execution"] == "今天未生成卖单"
    assert rows[0]["scheduler"] == "显式清仓直通，不做日内分批"
    assert rows[0]["未落原因"] == "缺少价格，今天无法生成卖单"



def test_build_explicit_sell_readout_marks_locked_position_with_human_reason() -> None:
    signals = [
        {
            "symbol": "000004.SZ",
            "signal_action": "sell",
            "target_position": 0.0,
            "owner_trader": "stable",
            "seat_id": "stable",
            "sellable_shares": 0.0,
            "locked_shares_today": 100.0,
            "reasoning": "held_exit_minimal(trend_ok=False,low_vol=True)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "no_orders"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000004.SZ": {
                        "local_urgency_source": "explicit_sell_bypass",
                    }
                }
            },
        }
    }

    out = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；直通清仓 1 条；原因=执行层今天没有形成卖单，请继续检查订单转换摘要"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["execution"] == "今天未生成卖单"
    assert rows[0]["scheduler"] == "显式清仓直通，不做日内分批"
    assert rows[0]["未落原因"] == "今天不可卖，新增仓位仍在锁定中（T+1）"


def test_build_reduce_readout_summarizes_owner_reason_and_execution() -> None:
    signals = [
        {
            "symbol": "000005.SZ",
            "signal_action": "reduce",
            "target_position": 0.03,
            "local_intended_target_position_before_position_sizing": 0.03,
            "owner_trader": "stable",
            "seat_id": "stable",
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
            "reasoning": "held_reduce_minimal(trend_ok=True,low_vol=True)",
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260311",
            },
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "sell_only"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000005.SZ": {
                        "local_urgency_source": "static_urgency_v1_baseline",
                        "current_position": 0.08,
                        "final_target_position": 0.03,
                        "scheduled_target_today": 0.05,
                    }
                }
            },
        }
    }
    orders = [
        {"symbol": "000005.SZ", "action": "sell", "owner_trader": "stable"},
    ]

    out = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=orders)
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "减仓信号 1 条；已落减仓卖单 1 条；学习意图=000005.SZ->3.0%；原因=减仓信号已真正落成卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
    )
    assert out.get("with_order_count") == 1
    assert out.get("no_order_count") == 0
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows == [
        {
            "symbol": "000005.SZ",
            "trader": "稳健席位",
            "plan_action": "减仓到计划目标",
            "reason": "持仓轻度走弱，先减仓保护利润",
            "execution": "已生成卖单",
            "scheduler": "按调度推进（static_urgency_v1_baseline）",
            "学习意图仓位": "3.0%",
            "输入配方": "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311",
        }
    ]



def test_build_reduce_readout_marks_missing_order_with_human_reason() -> None:
    signals = [
        {
            "symbol": "000006.SZ",
            "signal_action": "reduce",
            "target_position": 0.03,
            "local_intended_target_position_before_position_sizing": 0.03,
            "owner_trader": "trend",
            "seat_id": "trend",
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq0__portfolio5",
                "latest_complete_trade_date": "20260311",
            },
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "no_orders"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000006.SZ": {
                        "local_urgency_source": "static_urgency_v1_baseline",
                        "current_position": 0.08,
                        "final_target_position": 0.03,
                        "scheduled_target_today": 0.05,
                    }
                }
            },
        }
    }

    out = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000006.SZ->3.0%；"
        "原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260311"
    )
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "趋势席位"
    assert rows[0]["reason"] == "团队层保留了席位减仓意图"
    assert rows[0]["execution"] == "今天未生成卖单"
    assert rows[0]["scheduler"] == "按调度推进（static_urgency_v1_baseline）"
    assert rows[0]["学习意图仓位"] == "3.0%"
    assert rows[0]["未落原因"] == "今天仍按日内分批推进，减仓只先推进一部分，A 股一手凑整下可能未落单"
    assert rows[0]["输入配方"] == "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260311"

def test_build_seat_state_snapshot_readout_from_trader_evidence() -> None:
    trader_evidence = {
        "seat_state_snapshot_summary": {
            "as_of_date": "2026-03-07",
            "facts_only": True,
            "read_only": True,
            "seat_count": 2,
            "source_versions": {"budget_version": "team_seat_budget_v1"},
        },
        "seat_state_snapshot_summary_by_trader": {
            "stable": {
                "seat_id": "stable",
                "owner_trader": "stable",
                "status": "active",
                "approved_buying_power": 6000.0,
                "deployable_cash": 12345.67,
                "committed_capital": 45678.9,
                "constraints_applied": ["industry_crowding"],
                "performance_evidence_status": "ok",
                "positions_summary": {"symbol_count": 2, "sellable_symbol_count": 1, "locked_symbol_count": 1},
                "evidence_source_summary": {
                    "seat_ledger_status": "ok",
                    "account_exposure_status": "success",
                    "performance_evidence_status": "ok",
                    "risk_hard_limits_status": "unknown",
                },
            }
        },
    }

    out = _build_seat_state_snapshot_readout(trader_evidence)
    assert isinstance(out, dict)
    assert out.get("summary_line") == "计划日=2026-03-07；席位数=2；预算版本=team_seat_budget_v1"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "稳健席位"
    assert rows[0]["approved_buying_power"] == "6,000.00"
    assert rows[0]["deployable_cash"] == "12,345.67"
    assert rows[0]["committed_capital"] == "45,678.90"
    assert rows[0]["positions"] == "总2 / 可卖1 / 锁定1"
    assert rows[0]["constraints"] == "行业过于集中"


def test_build_single_trader_seat_state_action_readout_surfaces_limited_buy() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "trend",
        {
            "action_counts": {"buy": 2, "hold": 1, "sell": 0},
            "seat_action_mode_counts": {"limited_buy": 2},
            "seat_blocked_count": 0,
            "cash_reserve_ratio_avg": 0.2,
            "cash_reserve_ratio_max": 0.3,
            "non_buy_reason_counts": {"seat_blocked": 1},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "趋势席位"
    assert out.get("headline") == "席位限制缩买 2 次"
    assert "buy=2" in str(out.get("summary_line") or "")
    assert "缩买=2" in str(out.get("summary_line") or "")
    assert "保留现金均值=20.0%" in str(out.get("summary_line") or "")
    assert "席位限制阻断新买入=1" in str(out.get("note") or "")


def test_build_single_trader_seat_state_action_readout_surfaces_held_add_separately() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "stable",
        {
            "action_counts": {"buy": 1, "hold": 0, "sell": 0},
            "seat_action_mode_counts": {"active_buy": 1},
            "held_add_count": 1,
            "seat_blocked_count": 0,
            "cash_reserve_ratio_avg": 0.15,
            "cash_reserve_ratio_max": 0.2,
            "non_buy_reason_counts": {},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "稳健席位"
    assert out.get("headline") == "已出现持仓后谨慎加仓 1 次"
    assert "buy=1" in str(out.get("summary_line") or "")
    assert "持仓谨慎加仓=1" in str(out.get("summary_line") or "")
    assert "保留现金均值=15.0%" in str(out.get("summary_line") or "")


def test_build_single_trader_seat_state_action_readout_surfaces_structured_held_snapshot_readout() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "stable",
        {
            "action_counts": {"buy": 1, "hold": 0, "sell": 0},
            "seat_action_mode_counts": {"active_buy": 1},
            "held_add_count": 1,
            "cash_reserve_ratio_avg": 0.15,
            "held_reasoning_snapshot_reason_counts": {"held_add_minimal": 1},
            "held_reasoning_snapshot_examples": [
                {
                    "symbol": "000001.SZ",
                    "reasoning_key": "held_add_minimal",
                    "current_position_ratio": 0.02,
                    "target_position": 0.05,
                    "approved_buying_power": 2000.0,
                    "deployable_cash": 8000.0,
                    "style_metrics": {"trend_strength": 0.03},
                }
            ],
        },
    )
    assert isinstance(out, dict)
    assert "持仓原因=保守加仓1次" in str(out.get("summary_line") or "")
    assert "样例=000001.SZ 保守加仓" in str(out.get("note") or "")
    assert "当前仓位=2.0%->目标=5.0%" in str(out.get("note") or "")
    assert "可批资金=2,000.00" in str(out.get("note") or "")
    assert "可动用=8,000.00" in str(out.get("note") or "")
    assert "趋势强度=3.0%" in str(out.get("note") or "")
    held_rows = out.get("held_reasoning_rows") if isinstance(out.get("held_reasoning_rows"), list) else []
    assert held_rows[0]["标的"] == "000001.SZ"
    assert held_rows[0]["动作原因"] == "保守加仓"
    assert held_rows[0]["当前仓位"] == "2.0%"
    assert held_rows[0]["目标仓位"] == "5.0%"
    assert held_rows[0]["可批资金"] == "2,000.00"
    assert held_rows[0]["可动用"] == "8,000.00"
    assert held_rows[0]["趋势强度"] == "3.0%"


def test_build_team_trader_seat_state_action_evidence_rows_flattens_examples() -> None:
    rows = _build_team_trader_seat_state_action_evidence_rows(
        [
            {
                "trader": "稳健席位",
                "held_reasoning_rows": [
                    {
                        "标的": "000001.SZ",
                        "动作原因": "保守加仓",
                        "当前仓位": "2.0%",
                        "目标仓位": "5.0%",
                        "可批资金": "2,000.00",
                        "可动用": "8,000.00",
                        "趋势强度": "3.0%",
                    }
                ],
            }
        ]
    )
    assert rows == [
        {
            "席位": "稳健席位",
            "标的": "000001.SZ",
            "动作原因": "保守加仓",
            "当前仓位": "2.0%",
            "目标仓位": "5.0%",
            "可批资金": "2,000.00",
            "可动用": "8,000.00",
            "趋势强度": "3.0%",
        }
    ]


def test_build_team_trader_held_reasoning_comparison_rows_keeps_one_row_per_trader() -> None:
    rows = _build_team_trader_held_reasoning_comparison_rows(
        [
            {
                "trader": "稳健席位",
                "headline": "已出现已持仓后保守加仓 1 次",
                "held_reasoning_rows": [
                    {
                        "标的": "000001.SZ",
                        "动作原因": "保守加仓",
                        "当前仓位": "2.0%",
                        "目标仓位": "5.0%",
                        "可批资金": "2,000.00",
                        "可动用": "8,000.00",
                        "趋势强度": "3.0%",
                    }
                ],
            },
            {
                "trader": "趋势席位",
                "headline": "已出现最小减仓判断 1 次",
                "held_reasoning_rows": [
                    {
                        "标的": "000002.SZ",
                        "动作原因": "减仓保护",
                        "当前仓位": "8.0%",
                        "目标仓位": "3.0%",
                        "可批资金": "-",
                        "可动用": "-",
                        "趋势强度": "1.0%",
                    }
                ],
            },
        ]
    )
    assert rows == [
        {
            "席位": "稳健席位",
            "主动作": "保守加仓",
            "当前仓位": "2.0%",
            "目标仓位": "5.0%",
            "可批资金": "2,000.00",
            "可动用": "8,000.00",
            "趋势强度": "3.0%",
            "异常提示": "-",
            "动作摘要": "已出现已持仓后保守加仓 1 次",
        },
        {
            "席位": "趋势席位",
            "主动作": "减仓保护",
            "当前仓位": "8.0%",
            "目标仓位": "3.0%",
            "可批资金": "-",
            "可动用": "-",
            "趋势强度": "1.0%",
            "异常提示": "-",
            "动作摘要": "已出现最小减仓判断 1 次",
        },
    ]


def test_build_team_trader_held_reasoning_comparison_summary_line_humanizes_core_actions() -> None:
    text = _build_team_trader_held_reasoning_comparison_summary_line(
        [
            {"席位": "稳健席位", "主动作": "保守加仓"},
            {"席位": "趋势席位", "主动作": "减仓保护"},
        ]
    )
    assert text == "4个席位持仓动作对比：稳健席位=保守加仓；趋势席位=减仓保护"


def test_build_team_trader_held_reasoning_comparison_rows_marks_anomalies() -> None:
    rows = _build_team_trader_held_reasoning_comparison_rows(
        [
            {
                "trader": "稳健席位",
                "headline": "已出现已持仓后保守加仓 1 次",
                "held_reasoning_rows": [
                    {
                        "标的": "000001.SZ",
                        "动作原因": "保守加仓",
                        "当前仓位": "9.0%",
                        "目标仓位": "12.0%",
                        "可批资金": "0.00",
                        "可动用": "0.00",
                        "趋势强度": "1.0%",
                    }
                ],
            },
            {
                "trader": "探索席位",
                "headline": "今天以持仓观察为主（1 次）",
                "held_reasoning_rows": [
                    {
                        "标的": "000003.SZ",
                        "动作原因": "继续观察",
                        "当前仓位": "8.0%",
                        "目标仓位": "8.0%",
                        "可批资金": "-",
                        "可动用": "-",
                        "趋势强度": "1.0%",
                    }
                ],
            },
        ]
    )
    assert rows[0]["异常提示"] == "高仓位仍想加仓；趋势偏弱仍想加仓；预算已接近用尽"
    assert rows[1]["异常提示"] == "高仓位继续观察；趋势偏弱仍未减仓"


def test_build_team_trader_held_reasoning_alert_summary_line_surfaces_flagged_traders() -> None:
    text = _build_team_trader_held_reasoning_alert_summary_line(
        [
            {"席位": "稳健席位", "异常提示": "高仓位仍想加仓"},
            {"席位": "趋势席位", "异常提示": "-"},
            {"席位": "探索席位", "异常提示": "趋势偏弱仍未减仓"},
        ]
    )
    assert text == "重点盯盘：稳健席位=高仓位仍想加仓；探索席位=趋势偏弱仍未减仓"


def test_build_team_trader_held_add_summary_line_surfaces_business_sentence() -> None:
    text = _build_team_trader_held_add_summary_line([
        {
            "trader": "稳健席位",
            "held_add_count": 1,
            "summary_line": "buy=1；hold=0；sell=0；持仓保守加仓=1；保留现金均值=15.0%",
        },
        {
            "trader": "趋势席位",
            "held_add_count": 0,
        },
    ])
    assert text == "本轮已观察到持仓后谨慎加仓：稳健席位 1 次"


def test_build_single_trader_seat_state_action_readout_surfaces_active_buy() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "opportunistic",
        {
            "action_counts": {"buy": 3, "hold": 1, "sell": 0},
            "seat_action_mode_counts": {"active_buy": 3},
            "seat_blocked_count": 0,
            "cash_reserve_ratio_avg": 0.1,
            "cash_reserve_ratio_max": 0.15,
            "non_buy_reason_counts": {},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "机会席位"
    assert out.get("headline") == "今天以正常新增买入为主（3 次）"
    assert "buy=3" in str(out.get("summary_line") or "")
    assert "hold=1" in str(out.get("summary_line") or "")
    assert "保留现金均值=10.0%" in str(out.get("summary_line") or "")


def test_build_reduce_readout_prefers_local_intended_target_position_over_legacy_and_final_target() -> None:
    signals = [
        {
            "symbol": "000007.SZ",
            "signal_action": "reduce",
            "target_position": 0.05,
            "local_intended_target_position_before_position_sizing": 0.03,
            "local_intended_target_position_source": "learning_intent_successor_v1",
            "owner_trader": "trend",
            "seat_id": "trend",
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "sell_only"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000007.SZ": {
                        "local_urgency_source": "static_urgency_v1_baseline",
                        "current_position": 0.08,
                        "final_target_position": 0.05,
                        "scheduled_target_today": 0.06,
                    }
                }
            },
        }
    }

    out = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000007.SZ->3.0%；原因=存在显式卖出信号，但今天只有部分真正落成卖单"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["学习意图仓位"] == "3.0%"
    assert rows[0]["目标来源"] == "候选学习意图v1（仅隔离对照）"


def test_build_reduce_readout_does_not_fallback_to_legacy_learning_intent() -> None:
    signals = [
        {
            "symbol": "000007.SZ",
            "signal_action": "reduce",
            "target_position": 0.05,
            "owner_trader": "trend",
            "seat_id": "trend",
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "sell_only"},
            "rebalance_scheduler": {"per_symbol": {"000007.SZ": {}}},
        }
    }

    out = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert "学习意图=000007.SZ" not in str(out.get("summary_line") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert "学习意图仓位" not in rows[0]
    assert "目标来源" not in rows[0]


def test_build_signal_top_line_marks_held_add_not_new_buy() -> None:
    out = _build_signal_top_line(
        {
            "symbol": "000001.SZ",
            "target_position": 0.05,
            "local_intended_target_position_before_position_sizing": 0.05,
            "owner_trader": "stable",
            "seat_id": "stable",
            "seat_action_mode": "active_buy",
            "has_position": True,
            "reasoning": "held_add_minimal(trend_ok=True,low_vol=True)",
        }
    )
    assert out == "000001.SZ：稳健席位｜已持仓后保守加仓｜学习意图仓位=5.0%｜原因=已有持仓且趋势继续稳健，先保守加仓"


def test_build_signal_top_line_surfaces_learning_intent_successor_source() -> None:
    out = _build_signal_top_line(
        {
            "symbol": "000001.SZ",
            "target_position": 0.05,
            "local_intended_target_position_before_position_sizing": 0.06,
            "local_intended_target_position_source": "learning_intent_successor_v1",
            "learning_intent_behavior_source": "learning_intent_successor_v1",
            "owner_trader": "stable",
            "seat_id": "stable",
            "seat_action_mode": "active_buy",
            "has_position": True,
            "reasoning": "held_add_minimal(trend_ok=True,low_vol=True)",
        }
    )
    assert out == (
        "000001.SZ：稳健席位｜已持仓后保守加仓｜学习意图仓位=6.0%"
        "｜来源=候选学习意图v1（仅隔离对照）｜原因=已有持仓且趋势继续稳健，先保守加仓"
    )


def test_build_signal_top_line_appends_structured_held_snapshot_brief() -> None:
    out = _build_signal_top_line(
        {
            "symbol": "000001.SZ",
            "target_position": 0.05,
            "local_intended_target_position_before_position_sizing": 0.05,
            "owner_trader": "stable",
            "seat_id": "stable",
            "seat_action_mode": "active_buy",
            "has_position": True,
            "reasoning": "held_add_minimal(trend_ok=True,low_vol=True)",
            "held_reasoning_snapshot": {
                "reasoning_key": "held_add_minimal",
                "current_position_ratio": 0.02,
                "target_position": 0.05,
                "approved_buying_power": 2000.0,
                "deployable_cash": 8000.0,
                "style_metrics": {"trend_strength": 0.03},
            },
        }
    )
    assert out == (
        "000001.SZ：稳健席位｜已持仓后保守加仓｜学习意图仓位=5.0%｜原因=已有持仓且趋势继续稳健，先保守加仓"
        "｜结构化证据=当前仓位=2.0%->目标=5.0%；可批资金=2,000.00；可动用=8,000.00；趋势强度=3.0%"
    )


def test_build_signal_top_line_marks_plain_buy_as_new_position() -> None:
    out = _build_signal_top_line(
        {
            "symbol": "000002.SZ",
            "target_position": 0.08,
            "owner_trader": "trend",
            "seat_id": "trend",
            "seat_action_mode": "active_buy",
            "has_position": False,
            "reasoning": "trend_up_low_vol(trend_strength=0.03,vol=0.01)",
        }
    )
    assert out == "000002.SZ：趋势席位｜正常新买入｜计划目标仓位=8.0%｜原因=趋势向上且波动较低，正常新买入"


def test_build_signal_observation_brief_humanizes_schema_feature_set_and_trade_date() -> None:
    out = _build_signal_observation_brief(
        {
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260311",
            }
        }
    )
    assert out == "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"


def test_build_signal_observation_brief_surfaces_suspend_exemption_reason() -> None:
    out = _build_signal_observation_brief(
        {
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260306",
                "latest_date_based_complete_trade_date": "20260306",
                "observation_latest_complete_trade_date_resolution_status": "exact_date_based_with_suspend_exemption",
                "observation_cyq_suspend_exempt_symbol_count": 1,
                "observation_cyq_suspend_exempt_symbols_sample": ["600673.SH"],
            }
        }
    )
    assert out == "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260306｜停牌豁免=1只（样本=600673.SH）"


def test_build_signal_observation_brief_surfaces_roll_back_reason() -> None:
    out = _build_signal_observation_brief(
        {
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260213",
                "latest_date_based_complete_trade_date": "20260306",
                "observation_latest_complete_trade_date_resolution_status": "rolled_back_for_cyq_gap",
            }
        }
    )
    assert out == "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260213｜日期快照齐日=20260306；筹码对齐后回退到=20260213"


def test_build_signal_top_line_appends_observation_brief_when_training_evidence_exists() -> None:
    out = _build_signal_top_line(
        {
            "symbol": "000003.SZ",
            "target_position": 0.08,
            "owner_trader": "trend",
            "seat_id": "trend",
            "seat_action_mode": "active_buy",
            "has_position": False,
            "reasoning": "trend_up_low_vol(trend_strength=0.03,vol=0.01)",
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260311",
            },
        }
    )
    assert out == (
        "000003.SZ：趋势席位｜正常新买入｜计划目标仓位=8.0%｜原因=趋势向上且波动较低，正常新买入"
        "｜输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
    )


def test_build_signal_observation_brief_appends_bucket_profile_when_present() -> None:
    out = _build_signal_observation_brief(
        {
            "training_evidence": {
                "observation_schema_version": "d1_observation_v1",
                "feature_set_id": "d1_observation_v1__tech21__fund0__sector7__cyq4__portfolio5",
                "latest_complete_trade_date": "20260311",
                "seat_target_bucket_count_effective": 6,
                "bucket_experiment_label": "trend_b6_even",
            }
        }
    )
    assert out == (
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
        "｜动作档位=6档（trend_b6_even）"
    )


def test_build_single_trader_seat_state_action_readout_surfaces_explorer_exit_human_readout() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "explorer",
        {
            "action_counts": {"buy": 0, "hold": 0, "sell": 1},
            "seat_action_mode_counts": {"held_exit": 1},
            "sell_signal_symbol_count": 1,
            "seat_blocked_count": 0,
            "sellable_symbol_count_max": 1,
            "non_buy_reason_counts": {"held_exit_minimal": 1},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "探索席位"
    assert out.get("headline") == "已出现最小卖出信号 1 只"
    assert "sell=1" in str(out.get("summary_line") or "")
    assert "卖出信号=1" in str(out.get("summary_line") or "")
    assert "持仓卖出判断=1" in str(out.get("summary_line") or "")
    assert "已有持仓触发最小卖出判断=1" in str(out.get("note") or "")


def test_build_single_trader_seat_state_action_readout_surfaces_explorer_keep_human_readout() -> None:
    out = _build_single_trader_seat_state_action_readout(
        "explorer",
        {
            "action_counts": {"buy": 0, "hold": 2, "sell": 0},
            "seat_action_mode_counts": {"held_keep": 2},
            "sell_signal_symbol_count": 0,
            "seat_blocked_count": 0,
            "non_buy_reason_counts": {"held_keep_minimal": 2},
        },
    )
    assert isinstance(out, dict)
    assert out.get("trader") == "探索席位"
    assert out.get("headline") == "今天以持仓观察为主（2 次）"
    assert "hold=2" in str(out.get("summary_line") or "")
    assert "持仓继续观察=2" in str(out.get("summary_line") or "")
    assert "已有持仓继续观察=2" in str(out.get("note") or "")


def test_build_explicit_sell_readout_supports_explorer_owner_and_execution_readout() -> None:
    signals = [
        {
            "symbol": "000009.SZ",
            "signal_action": "sell",
            "target_position": 0.0,
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "rank_reason": "team_force_sell(owner_sell_signal_preserved)",
            "reasoning": "held_exit_minimal(anomaly_broken=True)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "sell_only"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000009.SZ": {
                        "local_urgency_source": "explicit_sell_bypass",
                    }
                }
            },
        }
    }
    orders = [
        {"symbol": "000009.SZ", "action": "sell", "owner_trader": "explorer"},
    ]

    out = _build_explicit_sell_readout(signals=signals, diagnostics=diagnostics, orders=orders)
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 1 条；直通清仓 1 条；原因=显式卖出已真正落成卖单"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows == [
        {
            "symbol": "000009.SZ",
            "trader": "探索席位",
            "plan_action": "清仓卖出",
            "reason": "持仓趋势/波动转弱，触发最小清仓",
            "execution": "已生成卖单",
            "scheduler": "显式清仓直通，不做日内分批",
        }
    ]


def test_build_reduce_readout_supports_explorer_owner_and_missing_execution_readout() -> None:
    signals = [
        {
            "symbol": "000010.SZ",
            "signal_action": "reduce",
            "target_position": 0.02,
            "local_intended_target_position_before_position_sizing": 0.02,
            "owner_trader": "explorer",
            "seat_id": "explorer",
            "rank_reason": "team_reduce(owner_reduce_signal_preserved)",
            "reasoning": "held_reduce_minimal(anomaly_fading=True)",
        }
    ]
    diagnostics = {
        "executable_orders": {
            "summary": {"reason_code": "no_orders"},
            "rebalance_scheduler": {
                "per_symbol": {
                    "000010.SZ": {
                        "local_urgency_source": "static_urgency_v1_baseline",
                        "current_position": 0.08,
                        "final_target_position": 0.02,
                        "scheduled_target_today": 0.05,
                    }
                }
            },
        }
    }

    out = _build_reduce_readout(signals=signals, diagnostics=diagnostics, orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000010.SZ->2.0%；原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows == [
        {
            "symbol": "000010.SZ",
            "trader": "探索席位",
            "plan_action": "减仓到计划目标",
            "reason": "持仓轻度走弱，先减仓保护利润",
            "execution": "今天未生成卖单",
            "scheduler": "按调度推进（static_urgency_v1_baseline）",
            "学习意图仓位": "2.0%",
            "未落原因": "今天仍按日内分批推进，减仓只先推进一部分，A 股一手凑整下可能未落单",
        }
    ]

def test_build_phase25_verify_readout_surfaces_explorer_defer_row() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
                "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
                "next_focus": "继续补 preferred horizon 下的收益对照",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "ok",
                "traders_total": 4,
                "traders_beating_equal_weight": 0,
                "by_trader": {
                    "explorer": {
                        "decision": "defer",
                        "business_readout": {
                            "headline": "探索席位 在 60 交易日窗口内仍未跑赢 equal_weight，当前不建议立即补 held_add",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=1.0%；equal_weight=3.0%；delta=-2.0%",
                        }
                    }
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    assert isinstance(out, dict)
    assert "跑赢基准=0/4" in str(out.get("summary_line") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 在 60 交易日窗口内仍未跑赢 equal_weight，当前不建议立即补 held_add"
    assert "delta=-2.0%" in str(rows[0]["note"] or "")


def test_build_phase25_verify_readout_surfaces_explorer_c2_defer_note() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
                "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
                "next_focus": "继续补 preferred horizon 下的收益对照",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "ok",
                "traders_total": 4,
                "traders_beating_equal_weight": 1,
                "by_trader": {
                    "explorer": {
                        "decision": "pass",
                        "business_readout": {
                            "headline": "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight，可继续推进 held_add 准入评估",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=7.0%；equal_weight=2.0%；delta=5.0%；C2对照=实验对照未齐：缺收益/回撤/换手完整对照；C2结论=当前可继续观察，不建议立即补 held_add",
                        }
                    }
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "探索席位"
    assert "C2对照=实验对照未齐：缺收益/回撤/换手完整对照" in str(rows[0]["note"] or "")
    assert "C2结论=当前可继续观察，不建议立即补 held_add" in str(rows[0]["note"] or "")


def test_build_phase25_verify_readout_surfaces_explorer_fail_row() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "P2.5 验收当前先卡在本地数据覆盖",
                "claim_boundary": "当前不能根据 scheduled offline_eval 对赚钱性做正负结论",
                "next_focus": "先补齐本地行情覆盖，再继续业务验收",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "data_blocked_empty_universe",
                "traders_total": 4,
                "traders_beating_equal_weight": 0,
                "by_trader": {
                    "explorer": {
                        "decision": "fail",
                        "business_readout": {
                            "headline": "探索席位 当前先卡在本地数据覆盖，当前不建议补 held_add",
                            "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%",
                        }
                    }
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 当前先卡在本地数据覆盖，当前不建议补 held_add"
    assert "计划覆盖=100.0%" in str(rows[0]["note"] or "")
    assert "C2对照=" not in str(rows[0]["note"] or "")




def test_build_phase25_verify_readout_fail_closed_when_business_fields_missing() -> None:
    diagnostics = {
        "phase25_verify_summary": {
            "business_readout": {
                "headline": "",
                "claim_boundary": "",
                "next_focus": "",
            },
            "training_sufficiency_summary": {"status": "ok"},
            "offline_eval_verify_summary": {
                "status": "ok",
                "traders_total": 1,
                "traders_beating_equal_weight": 0,
                "by_trader": {
                    "explorer": {
                        "business_readout": {
                            "headline": "",
                            "note": "",
                        }
                    }
                },
            },
            "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
        }
    }

    out = _build_phase25_verify_readout(diagnostics)
    assert isinstance(out, dict)
    assert out.get("headline") == "P2.5 证据不足，当前仅供人工复核"
    assert out.get("claim_boundary") == "当前缺少完整业务结论字段，不能宣称已证明更赚钱"
    assert out.get("next_focus") == "先补齐 headline / claim_boundary / next_focus 后，再继续业务验收"
    assert "结论字段缺失=headline/claim_boundary/next_focus" in str(out.get("summary_line") or "")
    rows = out.get("rows") if isinstance(out.get("rows"), list) else []
    assert rows[0]["headline"] == "探索席位 指标摘要缺失，当前仅供人工复核"
    assert rows[0]["note"] == "指标摘要缺失，仅供人工复核"
