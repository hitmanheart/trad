"""
文件路径：tests/unit/test_trading_plan_page_team_seat_readout.py
文件名：test_trading_plan_page_team_seat_readout.py
文件职责：验证交易计划页对团队席位预算/拥挤度 diagnostics 的人话读板转换，避免 UI 继续沿用"只看 trader 贡献就能解释最终交易"的旧口径。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TypeGuard

import pytest

from zui.pages.trading_plan_page import (
    _build_d1_observation_contract_brief,
    _build_final_plan_summary_rows,
    _build_learned_fields_verify_readout,
    _build_order_policy_scope_readout,
    _build_phase25_verify_readout,
    _build_position_sizing_reason_sheet,
    _build_single_trader_seat_state_action_readout,
    _build_team_seat_risk_readout,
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


def _write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _is_row_list(value: object) -> TypeGuard[list[dict[str, object]]]:
    return isinstance(value, list) and all(isinstance(row, dict) for row in value)


def _required_row_list(value: object) -> list[dict[str, object]]:
    assert _is_row_list(value)
    return value


def _required_mapping(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _required_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _rl_serving_trader_diag(summary: dict[str, object]) -> dict[str, object]:
    return {
        "decision_source": RL_INCUMBENT_DECISION_SOURCE,
        "rl_serving_summary": {
            "decision_source": RL_INCUMBENT_DECISION_SOURCE,
            **summary,
        },
    }


def _position_sizing_reason_plan(
    *,
    per_trader: dict[str, object],
    root_fields: dict[str, object] | None = None,
) -> dict[str, object]:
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
) -> dict[str, object]:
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
) -> dict[str, object]:
    out: dict[str, object] = {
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
    reason_counts = _required_mapping(out.get("override_reason_counts_human"))
    assert _required_int(reason_counts["行业过于集中"]) == 2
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
    human = _required_mapping(out.get("override_reason_counts_human"))
    assert _required_int(human["止损规则触发后，账户层下调了目标仓位"]) == 1
    assert _required_int(human["单票仓位超过上限，账户层按上限裁剪了目标仓位"]) == 1
    assert _required_int(
        human["历史兼容产物：旧计划里曾用它表示缺少退出信号时的续持留痕；当前 canonical 新计划不再生产这类正式语义"]
    ) == 1
    assert _required_int(human["账户总仓位超过正式上限后，系统按总暴露硬上限裁剪了目标仓位"]) == 1
    assert _required_int(human["今日买入预算不够，系统按买入换手上限下调了目标仓位"]) == 1
    assert _required_int(human["今日卖出预算不够，系统按卖出换手上限放缓了减仓节奏"]) == 1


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
    diagnostics: dict[str, object] = {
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
    rows = _required_row_list(out.get("rows"))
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


def test_build_position_sizing_reason_sheet_surfaces_auto_review_and_symbol_scaling(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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
    decision_rows = _required_row_list(out.get("decision_rows"))
    governance_rows = _required_row_list(out.get("governance_rows"))
    bayes_rows = _required_row_list(out.get("bayes_rows"))
    per_symbol_rows = _required_row_list(out.get("per_symbol_rows"))
    assert decision_rows[0]["值"] == "auto"
    assert any(row["字段"] == "本周策略结论" and row["值"] == "kelly_cap_only" for row in governance_rows)
    assert any(
        row["字段"] == "Bayes 未通过原因" and "缺少 score->return 校准证据" in str(row["值"])
        for row in bayes_rows
    )
    assert per_symbol_rows[0]["标的"] == "000001.SZ"
    assert per_symbol_rows[0]["最终目标仓位"] == "10.00%"


def test_build_position_sizing_reason_sheet_summarizes_sell_only_final_actions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)

    out = _build_position_sizing_reason_sheet(
        {
            "signals": [
                {"symbol": "300124.SZ", "signal_action": "sell"},
                {"symbol": "603019.SH", "signal_action": "sell"},
            ],
            "trading_plan": {
                "orders": [
                    {"symbol": "300124.SZ", "action": "sell"},
                    {"symbol": "603019.SH", "action": "sell"},
                ]
            },
            "diagnostics": {
                "position_sizing": {"mode_effective": "market_regime_position_overlay_v1"},
                "executable_orders": {"summary": {"reason_code": "sell_only"}},
                "risk_trade_permissions": {
                    "allow_new_buy": False,
                    "allow_reduce_sell": True,
                    "allow_hold": True,
                    "permission_mode": "sell_only",
                },
                "risk_hard_limits": {
                    "reasons": ["peak_drawdown_breached:0.117696>=0.100000", "reentry_governance:wait"],
                    "evidence": {"reentry_governance": {"reason": "recovery_evidence_not_ready"}},
                },
            },
        }
    )

    summary = str(out.get("final_action_summary_line") or "")
    assert "没有买入订单" in summary
    assert "卖出/减仓订单 2 条" in summary
    assert "当天只生成了卖单" in summary
    assert "交易权限=只允许卖出/减仓" in summary
    assert "峰值回撤超过阈值" in summary
    assert "上游正式信号没有买入/加仓" in summary


def test_build_position_sizing_reason_sheet_surfaces_market_regime_overlay(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    rows = _required_row_list(out.get("market_regime_rows"))
    assert rows[0]["字段"] == "市场四档状态"
    assert "强势" in str(rows[0]["值"])
    assert any(row["字段"] == "四档正式上限" and row["值"] == "30.00%" for row in rows)
    assert any(row["字段"] == "边界说明" and "不读取低置信 MarketEnv" in str(row["值"]) for row in rows)


def test_build_position_sizing_reason_sheet_hides_not_applicable_bayes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    _write_json(
        tmp_path / "runtime_data" / "weekly_governance_review_last.json",
        {
            "results": {
                "position_sizing_auto_review": {
                    "status": "partial_error",
                    "compare_refresh": {},
                    "policy": {"mode_selected": "kelly_cap_only", "reason": "valid=0/52 windows"},
                    "promotion": {"changed": False, "status": "unchanged"},
                }
            }
        },
    )

    out = _build_position_sizing_reason_sheet(
        {
            "diagnostics": {
                "position_sizing": {
                    "mode_effective": "market_regime_position_overlay_v1",
                    "bayes_gate": {"status": "not_applicable"},
                    "auto_mode_resolution": {"status": "not_applicable"},
                }
            }
        }
    )

    assert out.get("bayes_rows") == []
    assert out.get("auto_rows") == []
    assert (
        str(out.get("headline") or "")
        == "今天最终仓位模式：市场四态仓位上限v1（正式默认）｜本周自动复评：证据不足，沿用基线"
    )
    governance_rows = _required_row_list(out.get("governance_rows"))
    assert any(
        row.get("字段") == "本周自动复评状态" and row.get("值") == "证据不足，沿用基线"
        for row in governance_rows
    )


def test_build_position_sizing_reason_sheet_surfaces_rl_signal_reason_rows(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    stock_basic = tmp_path / "trad_data" / "unified" / "raw" / "stock" / "basic" / "stock_basic_20260704.csv"
    stock_basic.parent.mkdir(parents=True, exist_ok=True)
    stock_basic.write_text("ts_code,symbol,name\nAAA.SZ,AAA.SZ,示例股份\n", encoding="utf-8")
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
    rows = _required_row_list(out.get("rl_signal_rows"))
    assert len(rows) == 1
    assert rows[0]["标的"] == "示例股份 AAA.SZ"
    assert rows[0]["席位"] == "稳健席位"
    assert rows[0]["当前仓位"] == "2.00%"
    assert rows[0]["学习意图仓位"] == "12.00%"
    assert rows[0]["意图来源"] == "候选学习意图v1（仅隔离对照）"
    assert rows[0]["意图缺口"] == "10.00%"
    assert rows[0]["推进速度"] == "88.00%｜候选学习意图v1（仅隔离对照）"
    assert rows[0]["预算状态"] == "受阻｜席位可买资金已耗尽；可动用现金已耗尽"
    assert rows[0]["模型工件"] == "artifact-stable-001"
    assert rows[0]["分数来源"] == "trader_rl_serving_composite_v1"


def test_build_position_sizing_reason_sheet_surfaces_portfolio_context_guard_readout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    guard = _required_mapping(out.get("portfolio_context_guard"))
    assert "已核对 2 个 RL 席位输入护栏" in str(guard.get("summary_line") or "")
    assert "统一保留=seat_state_snapshot" in str(guard.get("summary_line") or "")
    assert "本次共挡掉 3 个终局类字段" in str(guard.get("summary_line") or "")
    assert "只该看席位快照" in str(guard.get("note") or "")
    rows = _required_row_list(guard.get("rows"))
    assert rows[0]["席位"] == "稳健席位"
    assert rows[0]["护栏策略"] == "seat_state_snapshot_only_v1"
    assert rows[0]["保留输入"] == "seat_state_snapshot"
    assert rows[0]["挡掉终局类字段"] == "team_gate、promotion_evidence"
    assert rows[1]["席位"] == "趋势席位"
    assert rows[1]["挡掉终局类字段"] == "capital_scale_hint"


def test_build_position_sizing_reason_sheet_surfaces_step_c_shadow_readout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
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

    shadow = _required_mapping(out.get("step_c_shadow_readout"))
    assert "已核对 2 个 RL 席位的 Step C 局部 shadow" in str(shadow.get("summary_line") or "")
    assert "通过=1" in str(shadow.get("summary_line") or "")
    assert "字段=ranked_symbols、selection_scores_raw" in str(shadow.get("summary_line") or "")
    assert "不是比谁更赚钱" in str(shadow.get("note") or "")
    assert "不代表允许删除 RL 输入或改变订单仓位" in str(shadow.get("note") or "")
    rows = _required_row_list(shadow.get("rows"))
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
    rows = _required_row_list(out.get("rows"))
    assert rows[0]["trader"] == "稳健席位"
    assert "动作桶=5档" in str(rows[0]["headline"] or "")
    assert "实验=stable_b5_default" in str(rows[0]["headline"] or "")



def test_build_phase25_verify_readout_surfaces_explorer_profitability_row() -> None:
    diagnostics: dict[str, object] = {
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
    rows = _required_row_list(out.get("rows"))
    assert rows[0]["trader"] == "稳健席位"
    assert rows[1]["trader"] == "探索席位"
    assert "动作桶=5档（stable_b5_default）" in str(rows[0]["note"] or "")
    assert rows[1]["headline"] == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "delta=5.0%" in str(rows[1]["note"] or "")
    assert "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260306" in str(rows[1]["note"] or "")


def test_build_phase25_verify_readout_surfaces_explorer_c2_pass_note() -> None:
    diagnostics: dict[str, object] = {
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
    rows = _required_row_list(out.get("rows"))
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in str(rows[0]["note"] or "")
    assert "C2结论=可进入最小 held_add 实验" in str(rows[0]["note"] or "")


def test_build_team_seat_risk_readout_from_full_diagnostics() -> None:
    diagnostics: dict[str, object] = {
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
    diagnostics: dict[str, object] = {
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
    diagnostics: dict[str, object] = {
        "team_seat_budget": {
            "evidence_source_summary": {
                "seat_ledger": {"status": "ok"},
                "account_exposure": {"status": "success"},
                "performance_evidence": {"status": "ok"},
                "risk_hard_limits": {"status": "unknown"},
            },
            "seats": {
                "stable": {
                    "status": "active",
                    "constraints_applied": [],
                    "deployable_cash": 12345.67,
                    "owned_signal_count": 0,
                    "current_position_count": 2,
                    "performance_evidence": {"status": "ok", "available_horizons": [5, 20]},
                },
                "trend": {
                    "status": "limited",
                    "constraints_applied": ["industry_crowding", "same_symbol_multi_seat_crowding"],
                    "deployable_cash": 2000.0,
                    "owned_signal_count": 0,
                    "current_position_count": 1,
                    "performance_evidence": {"status": "missing", "available_horizons": []},
                },
            },
        }
    }

    rows = _build_trader_team_seat_feedback_rows(diagnostics)
    assert isinstance(rows, list)
    assert len(rows) == 2
    assert rows[0]["trader"] == "稳健席位"
    assert rows[0]["seat_id"] == "stable"
    assert rows[0]["status"] == "正常"
    assert rows[0]["assigned_signals"] == 0
    assert rows[0]["constraints"] == "无明显限制"
    assert rows[0]["deployable_cash"] == "12,345.67"
    assert rows[0]["current_position_count"] == 2
    assert rows[0]["positions"] == 2
    assert rows[0]["performance"] == "已加载（5/20日）"
    assert rows[0]["evidence"] == "席位账本=已加载；总账户拥挤证据=已加载；历史表现证据=已加载；硬风控状态=未知"
    assert rows[1]["trader"] == "趋势席位"
    assert rows[1]["status"] == "受限"
    assert rows[1]["constraints"] == "行业过于集中；同一只股票被多个席位同时盯上"
    assert rows[1]["performance"] == "缺失"

