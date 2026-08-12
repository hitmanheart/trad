"""
文件路径：tests/unit/test_system_overview_team_seat_readout.py
文件名：test_system_overview_team_seat_readout.py
文件职责：验证系统概览页能从 trading_plan_offline_eval_last.json 中提取团队席位管理人话摘要，避免总览页继续只看收益表、不看团队层拥挤和席位限制。
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from zui.pages.system_overview_page import _extract_team_seat_readout_from_offline_eval


def _required_dict(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    narrowed: dict[str, object] = {}
    for key, nested_value in value.items():
        assert isinstance(key, str)
        narrowed[key] = nested_value
    return narrowed


def _required_rows(value: object) -> list[dict[str, object]]:
    assert isinstance(value, list)
    return [_required_dict(item) for item in value]


def _required_int(value: object) -> int:
    assert isinstance(value, int)
    return value


def _readout_dict(source: Mapping[str, object], key: str) -> dict[str, object]:
    return _required_dict(source.get(key))


def _readout_rows(source: Mapping[str, object], key: str) -> list[dict[str, object]]:
    return _required_rows(source.get(key))


def test_extract_team_seat_readout_from_offline_eval() -> None:
    payload: dict[str, object] = {
        "generated_at": "2026-03-08T15:00:00Z",
        "window_end": "2026-03-07",
        "inputs": {
            "trader_evidence_window_end": {
                "default": {
                    "seat_state_snapshot_summary": {
                        "as_of_date": "2026-03-07",
                        "facts_only": True,
                        "read_only": True,
                        "seat_count": 4,
                        "source_versions": {"budget_version": "team_seat_budget_v1"},
                    },
                    "seat_state_snapshot_summary_by_trader": {
                        "stable": {
                            "seat_id": "stable",
                            "owner_trader": "stable",
                            "status": "active",
                            "approved_buying_power": 5000.0,
                            "deployable_cash": 12000.0,
                            "committed_capital": 30000.0,
                            "constraints_applied": [],
                            "positions_summary": {"symbol_count": 2, "sellable_symbol_count": 1, "locked_symbol_count": 1},
                            "evidence_source_summary": {"account_snapshot_status": "ok", "account_exposure_status": "ok", "performance_evidence_status": "ok", "risk_hard_limits_status": "unknown"},
                        }
                    },
                }
            },
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "stable": {
                        "diagnostics": {
                            "trader": {
                                "seat_state_action_summary": {
                                    "action_counts": {"buy": 0, "hold": 3, "sell": 1},
                                    "seat_action_mode_counts": {"blocked": 2},
                                    "sell_signal_symbol_count": 1,
                                    "seat_blocked_count": 2,
                                    "cash_reserve_ratio_avg": 0.3,
                                    "cash_reserve_ratio_max": 0.5,
                                    "sellable_symbol_count_max": 1,
                                    "locked_symbol_count_max": 1,
                                    "non_buy_reason_counts": {"seat_blocked": 2},
                                }
                            }
                        }
                    },
                    "default": {
                        "diagnostics": {
                            "team_account_exposure_summary": {
                                "same_symbol_multi_seat_count": 2,
                                "same_symbol_multi_seat_preview": ["000001.SZ", "000002.SZ"],
                                "crowded_industry_count": 1,
                                "crowded_industry_preview": ["银行"],
                                "crowded_theme_count": 1,
                                "crowded_theme_preview": ["THS_A"],
                            },
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                                "active_seat_count": 2,
                                "limited_seat_count": 1,
                                "frozen_seat_count": 1,
                                "limited_seats_preview": ["trend"],
                                "frozen_seats_preview": ["explorer"],
                                "legacy_unassigned_symbol_count": 3,
                                "evidence_source_summary": {
                                    "account_snapshot_status": "missing",
                                    "account_exposure_status": "ok",
                                    "performance_evidence_status": "ok",
                                    "risk_hard_limits_status": "unknown",
                                },
                                "top_constraints": [
                                    {"reason": "industry_crowding", "seat_count": 2},
                                    {"reason": "same_symbol_multi_seat_crowding", "seat_count": 1},
                                ],
                            },
                            "team_seat_budget": {
                                "evidence_source_summary": {
                                    "account_snapshot": {"status": "missing"},
                                    "account_exposure": {"status": "ok"},
                                    "performance_evidence": {"status": "ok"},
                                    "risk_hard_limits": {"status": "unknown"},
                                },
                                "seats": {
                                    "stable": {
                                        "status": "active",
                                        "constraints_applied": [],
                                        "deployable_cash": 12000.0,
                                        "owned_signal_count": 2,
                                        "current_position_count": 2,
                                        "performance_evidence": {"status": "ok", "available_horizons": [20, 60]},
                                    },
                                    "trend": {
                                        "status": "limited",
                                        "constraints_applied": ["industry_crowding"],
                                        "deployable_cash": 2000.0,
                                        "owned_signal_count": 1,
                                        "current_position_count": 1,
                                        "performance_evidence": {"status": "missing", "available_horizons": []},
                                    },
                                },
                            },
                            "order_policy_scope_summary": {
                                "seat_count": 1,
                                "global_count": 2,
                                "missing_count": 0,
                                "override_reason_counts": {"industry_crowding": 2},
                            },
                            "explicit_sell_summary": {
                                "facts_only": True,
                                "sell_signal_count": 2,
                                "sell_order_count": 1,
                                "missing_sell_order_count": 1,
                                "explicit_sell_bypass_count": 1,
                                "execution_reason_code": "sell_only",
                            },
                            "reduce_summary": {
                                "facts_only": True,
                                "reduce_signal_count": 1,
                                "reduce_order_count": 0,
                                "missing_reduce_order_count": 1,
                                "target_positions_preview": [{"symbol": "000001.SZ", "target_position": 0.03}],
                                "execution_reason_code": "no_orders",
                            },
                            "learned_fields_verify_summary": {
                                "traders_total": 2,
                                "traders_ready_for_min_shadow_verify": 2,
                                "traders_with_shadow_sell_path_observed": 1,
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
                                            "note": "当前 learning_fields_shadow 只记录 latest snapshot，且由 env.reset() 后的空仓视角生成；shadow 未出现 sell，不等于训练期完全不会卖。动作桶=5档｜边缘桶占比=100.0%｜已用档位=2｜平均目标仓位=65.0%｜主用=bucket_4｜疑似桶位已贴边。卖出执行=2.0笔｜信号=止损=1.0/止盈=1.0｜平均已实现盈亏=-5.0%",
                                        },
                                    },
                                    "trend": {
                                        "stage": "shadow_sell_path_observed",
                                        "business_readout": {
                                            "headline": "已观察到卖出路径，但仍未到成熟交易员验收"
                                        },
                                    },
                                },
                            },
                            "phase25_verify_summary": {
                                "business_readout": {
                                    "headline": "P2.5 当前已有学习证据，但赚钱性仍未证明不回退",
                                    "claim_boundary": "当前不能宣称 RL 已在业务上证明更赚钱",
                                    "next_focus": "继续补 preferred horizon 下的收益对照",
                                },
                                "training_sufficiency_summary": {"status": "ok"},
                                "offline_eval_verify_summary": {
                                    "status": "ok",
                                    "traders_total": 2,
                                    "traders_beating_equal_weight": 1,
                                    "by_trader": {
                                        "stable": {
                                            "business_readout": {
                                                "headline": "稳健席位 在 60 交易日窗口内仍未跑赢 equal_weight",
                                                "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=1.0%；equal_weight=3.0%；delta=-2.0%；动作桶=5档（stable_b5_default）",
                                            }
                                        },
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
                                                "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=7.0%；equal_weight=2.0%；delta=5.0%",
                                            }
                                        },
                                    },
                                },
                                "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
                            },
                        }
                    }
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    assert readout.get("window_end") == "2026-03-07"
    assert readout.get("generated_at") == "2026-03-08T15:00:00Z"
    assert readout.get("same_symbol_count") == 2
    assert readout.get("crowded_industry_count") == 1
    assert readout.get("limited_count") == 1
    assert readout.get("frozen_count") == 1
    assert readout.get("limited_preview") == ["趋势席位（受限）"]
    assert readout.get("frozen_preview") == ["探索席位（冻结）"]
    assert readout.get("legacy_unassigned_symbol_count") == 3
    assert readout.get("evidence_status_line") == "账户快照=缺失；总账户拥挤证据=已加载；历史表现证据=已加载；硬风控状态=未知"
    rows = _readout_rows(readout, "trader_feedback_rows")
    assert rows[0]["trader"] == "稳健席位"
    assert rows[0]["status"] == "正常"
    assert rows[1]["trader"] == "趋势席位"
    assert rows[1]["constraints"] == "行业过于集中"
    action_rows = _readout_rows(readout, "seat_state_action_rows")
    assert action_rows[0]["trader"] == "稳健席位"
    assert action_rows[0]["headline"] == "席位限制阻断新买入 2 次"
    assert "保留现金均值=30.0%" in str(action_rows[0].get("summary_line") or "")
    seat_rows = _readout_rows(readout, "seat_state_snapshot_rows")
    assert seat_rows[0]["trader"] == "稳健席位"
    assert seat_rows[0]["approved_buying_power"] == "5,000.00"
    assert readout.get("seat_state_snapshot_summary_line") == "as_of=2026-03-07；seat_count=4；budget=team_seat_budget_v1"
    explicit_sell_summary = _readout_dict(readout, "explicit_sell_summary")
    assert explicit_sell_summary.get("sell_signal_count") == 2
    assert explicit_sell_summary.get("sell_order_count") == 1
    assert explicit_sell_summary.get("explicit_sell_bypass_count") == 1
    assert explicit_sell_summary.get("execution_reason_code") == "sell_only"
    assert explicit_sell_summary.get("execution_reason_human") == "存在显式卖出信号，但今天只有部分真正落成卖单"
    reduce_summary = _readout_dict(readout, "reduce_summary")
    assert reduce_summary.get("reduce_signal_count") == 1
    assert reduce_summary.get("reduce_order_count") == 0
    assert reduce_summary.get("missing_reduce_order_count") == 1
    assert reduce_summary.get("target_positions_preview") == [{"symbol": "000001.SZ", "target_position": 0.03}]
    assert reduce_summary.get("execution_reason_code") == "no_orders"
    assert reduce_summary.get("execution_reason_human") == "当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    order_scope = _readout_dict(readout, "order_policy_scope_summary")
    assert _required_int(order_scope.get("seat_count")) == 1
    assert _required_int(order_scope.get("global_count")) == 2
    assert _required_int(_required_dict(order_scope.get("override_reason_counts")).get("industry_crowding")) == 2
    assert _required_int(_required_dict(order_scope.get("override_reason_counts_human")).get("行业过于集中")) == 2
    assert str(order_scope.get("override_reason_summary_line") or "") == "行业过于集中=2"
    learned = _readout_dict(readout, "learned_fields_verify_readout")
    assert learned.get("headline") == "部分 trader 已观察到卖出路径，团队验收仍未完成"
    assert "snapshot偏保守=1" in str(learned.get("summary_line") or "")
    assert "桶位贴边=1" in str(learned.get("summary_line") or "")
    assert "完全不会卖" in str(learned.get("note") or "")
    assert "疑似桶位贴边的 trader=stable" in str(learned.get("note") or "")
    learned_rows = _readout_rows(learned, "rows")
    assert "卖出执行=2.0笔" in str(learned_rows[0].get("note") or "")
    phase25 = _readout_dict(readout, "phase25_verify_readout")
    assert phase25.get("headline") == "P2.5 当前已有学习证据，但赚钱性仍未证明不回退"
    assert phase25.get("claim_boundary") == "当前不能宣称 RL 已在业务上证明更赚钱"
    assert phase25.get("next_focus") == "继续补 preferred horizon 下的收益对照"
    assert "跑赢基准=1/2" in str(phase25.get("summary_line") or "")
    assert "领先指标=探索席位 sharpe=1.25 win_rate=60.0% profit_factor=1.70" in str(phase25.get("summary_line") or "")
    phase25_rows = _readout_rows(phase25, "rows")
    assert phase25_rows[0]["trader"] == "稳健席位"
    assert phase25_rows[1]["trader"] == "探索席位"
    assert "动作桶=5档（stable_b5_default）" in str(phase25_rows[0]["note"] or "")
    assert "delta=5.0%" in str(phase25_rows[1]["note"] or "")
    assert readout.get("top_constraints") == [
        {"reason": "行业过于集中", "seat_count": 2},
        {"reason": "同一只股票被多个席位同时盯上", "seat_count": 1},
    ]


def test_extract_team_seat_readout_from_offline_eval_missing_returns_none() -> None:
    assert _extract_team_seat_readout_from_offline_eval({"inputs": {}}) is None


def test_extract_team_seat_readout_from_offline_eval_keeps_prefilled_override_summary_line() -> None:
    payload: dict[str, object] = {
        "inputs": {
            "trader_evidence_window_end": {
                "default": {
                    "seat_state_snapshot_summary": {
                        "as_of_date": "2026-03-07",
                        "seat_count": 4,
                        "source_versions": {"budget_version": "team_seat_budget_v1"},
                    }
                }
            },
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                            },
                            "order_policy_scope_summary": {
                                "seat_count": 1,
                                "global_count": 1,
                                "missing_count": 0,
                                "override_reason_counts": {"industry_crowding": 1},
                                "override_reason_counts_human": {"行业过于集中": 1},
                                "override_reason_summary_line": "行业过于集中=1",
                            }
                        }
                    }
                }
            }
        }
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    order_scope = _readout_dict(readout, "order_policy_scope_summary")
    assert str(order_scope.get("override_reason_summary_line") or "") == "行业过于集中=1"


@pytest.mark.parametrize(
    "trader_key,expected_label",
    [
        ("stable", "稳健席位"),
        ("trend", "趋势席位"),
        ("opportunistic", "机会席位"),
        ("explorer", "探索席位"),
    ],
)
def test_extract_team_seat_readout_from_offline_eval_keeps_shared_reduce_rows_for_core_traders(
    trader_key: str,
    expected_label: str,
) -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    trader_key: {
                        "diagnostics": {
                            "trader": {
                                "seat_state_action_summary": {
                                    "action_counts": {"buy": 0, "hold": 2, "sell": 1},
                                    "seat_action_mode_counts": {"held_reduce": 1, "held_keep": 1},
                                    "sell_signal_symbol_count": 1,
                                    "seat_blocked_count": 0,
                                    "sellable_symbol_count_max": 1,
                                    "non_buy_reason_counts": {"held_reduce_minimal": 1, "held_keep_minimal": 1},
                                }
                            }
                        }
                    },
                    "default": {"diagnostics": {"team_seat_budget_summary": {"seat_count": 4}}},
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    rows = _readout_rows(readout, "seat_state_action_rows")
    assert len(rows) == 1
    assert rows[0]["trader"] == expected_label
    assert rows[0]["headline"] == "已出现最小减仓判断 1 次"
    assert "持仓减仓判断=1" in str(rows[0].get("summary_line") or "")
    assert "持仓继续观察=1" in str(rows[0].get("summary_line") or "")
    assert "已有持仓触发最小减仓判断=1" in str(rows[0].get("note") or "")



def test_extract_team_seat_readout_from_offline_eval_surfaces_limited_buy_row() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "trend": {
                        "diagnostics": {
                            "trader": {
                                "seat_state_action_summary": {
                                    "action_counts": {"buy": 2, "hold": 1, "sell": 0},
                                    "seat_action_mode_counts": {"limited_buy": 2},
                                    "seat_blocked_count": 0,
                                    "cash_reserve_ratio_avg": 0.2,
                                    "cash_reserve_ratio_max": 0.25,
                                    "non_buy_reason_counts": {"seat_blocked": 1},
                                }
                            }
                        }
                    },
                    "default": {"diagnostics": {"team_seat_budget_summary": {"seat_count": 4}}},
                }
            }
        },
    }
    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    rows = _readout_rows(readout, "seat_state_action_rows")
    assert len(rows) == 1
    assert rows[0]["trader"] == "趋势席位"
    assert rows[0]["headline"] == "席位限制缩买 2 次"
    assert "缩买=2" in str(rows[0].get("summary_line") or "")


def test_extract_team_seat_readout_from_offline_eval_surfaces_held_add_row(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from zui.pages.system_overview_page import _extract_team_seat_readout_from_offline_eval

    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "stable": {
                        "diagnostics": {
                            "trader": {
                                "seat_state_action_summary": {
                                    "action_counts": {"buy": 1, "hold": 0, "sell": 0},
                                    "seat_action_mode_counts": {"active_buy": 1},
                                    "held_add_count": 1,
                                    "cash_reserve_ratio_avg": 0.15,
                                    "cash_reserve_ratio_max": 0.2,
                                    "held_reasoning_snapshot_reason_counts": {"held_add_minimal": 1},
                                    "held_reasoning_snapshot_examples": [
                                        {
                                            "symbol": "000001.SZ",
                                            "reasoning_key": "held_add_minimal",
                                            "current_position_ratio": 0.09,
                                            "target_position": 0.12,
                                            "approved_buying_power": 0.0,
                                            "deployable_cash": 0.0,
                                            "style_metrics": {"trend_strength": 0.01},
                                        }
                                    ],
                                    "non_buy_reason_counts": {},
                                }
                            }
                        }
                    },
                    "default": {"diagnostics": {"team_seat_budget_summary": {"seat_count": 4}}}
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    rows = _readout_rows(readout, "seat_state_action_rows")
    assert rows[0]["headline"] == "已出现已持仓后保守加仓 1 次"
    assert "持仓保守加仓=1" in str(rows[0].get("summary_line") or "")
    assert "held原因=保守加仓1次" in str(rows[0].get("summary_line") or "")
    assert "结构化样例=000001.SZ 保守加仓" in str(rows[0].get("note") or "")
    evidence_rows = _readout_rows(readout, "seat_state_action_evidence_rows")
    assert evidence_rows[0]["席位"] == "稳健席位"
    assert evidence_rows[0]["标的"] == "000001.SZ"
    assert evidence_rows[0]["动作原因"] == "保守加仓"
    assert evidence_rows[0]["当前仓位"] == "9.0%"
    assert evidence_rows[0]["目标仓位"] == "12.0%"
    comparison_rows = _readout_rows(readout, "seat_state_action_comparison_rows")
    assert comparison_rows[0]["席位"] == "稳健席位"
    assert comparison_rows[0]["主动作"] == "保守加仓"
    assert comparison_rows[0]["动作摘要"] == "已出现已持仓后保守加仓 1 次"
    assert comparison_rows[0]["异常提示"] == "高仓位仍想加仓；趋势偏弱仍想加仓；预算已接近用尽"
    assert readout.get("seat_state_action_comparison_summary_line") == "4席位 held 对比：稳健席位=保守加仓"
    assert readout.get("seat_state_action_alert_summary_line") == "重点盯盘：稳健席位=高仓位仍想加仓；趋势偏弱仍想加仓；预算已接近用尽"
    assert readout.get("held_add_summary_line") == "本轮已观察到持仓后保守加仓：稳健席位 1 次"



def test_system_overview_action_summary_line_keeps_headline_and_details() -> None:
    seat_state_action_rows = [
        {
            "trader": "稳健席位",
            "headline": "已出现已持仓后保守加仓 1 次",
            "summary_line": "buy=1；hold=0；sell=0；持仓保守加仓=1；保留现金均值=15.0%",
        }
    ]
    summary = "；".join([
        f"{str(r.get('trader') or '')}={str(r.get('headline') or '')}" + (f"（{str(r.get('summary_line') or '').strip()}）" if str(r.get('summary_line') or '').strip() else "")
        for r in seat_state_action_rows[:3]
        if isinstance(r, dict)
    ])
    assert summary == "稳健席位=已出现已持仓后保守加仓 1 次（buy=1；hold=0；sell=0；持仓保守加仓=1；保留现金均值=15.0%）"


def test_extract_team_seat_readout_from_offline_eval_surfaces_explorer_exit_row() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "explorer": {
                        "diagnostics": {
                            "trader": {
                                "seat_state_action_summary": {
                                    "action_counts": {"buy": 0, "hold": 0, "sell": 1},
                                    "seat_action_mode_counts": {"held_exit": 1},
                                    "sell_signal_symbol_count": 1,
                                    "seat_blocked_count": 0,
                                    "sellable_symbol_count_max": 1,
                                    "non_buy_reason_counts": {"held_exit_minimal": 1},
                                }
                            }
                        }
                    },
                    "default": {"diagnostics": {"team_seat_budget_summary": {"seat_count": 4}}},
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    rows = _readout_rows(readout, "seat_state_action_rows")
    assert len(rows) == 1
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "已出现最小卖出信号 1 只"
    assert "持仓卖出判断=1" in str(rows[0].get("summary_line") or "")
    assert "已有持仓触发最小卖出判断=1" in str(rows[0].get("note") or "")

def test_extract_team_seat_readout_from_offline_eval_surfaces_explorer_c2_pass_phase25_row() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_account_exposure_summary": {
                                "same_symbol_multi_seat_count": 0,
                                "crowded_industry_count": 0,
                                "crowded_theme_count": 0,
                            },
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                                "active_seat_count": 1,
                                "limited_seat_count": 0,
                                "frozen_seat_count": 0,
                            },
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
                                                "note": "窗口=60TD；window_end=2026-03-07；计划覆盖=100.0%；candidate=7.0%；equal_weight=2.0%；delta=5.0%；C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%；实验对照=000004.SZ：基线继续观察/0.0%，实验保守加仓/5.0%，差值=+5.0%；C2结论=可进入最小 held_add 实验",
                                            }
                                        }
                                    },
                                },
                                "promotion_verify_summary": {"decision": "propose_pause_and_investigate"},
                            }
                        }
                    }
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    phase25 = _readout_dict(readout, "phase25_verify_readout")
    assert phase25.get("headline") == "P2.5 当前已有学习证据，但赚钱性仍未证明不回退"
    rows = _readout_rows(phase25, "rows")
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 在 60 交易日窗口内暂时跑赢 equal_weight"
    assert "C2对照=实验收益=9.0% | 当前收益=8.0% | 回撤多1.0% | 换手多4.0%" in str(rows[0].get("note") or "")
    assert "实验对照=000004.SZ：基线继续观察/0.0%，实验保守加仓/5.0%，差值=+5.0%" in str(rows[0].get("note") or "")
    assert "C2结论=可进入最小 held_add 实验" in str(rows[0].get("note") or "")


def test_extract_team_seat_readout_from_offline_eval_surfaces_explorer_fail_phase25_row() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_account_exposure_summary": {
                                "same_symbol_multi_seat_count": 0,
                                "crowded_industry_count": 0,
                                "crowded_theme_count": 0,
                            },
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                                "active_seat_count": 1,
                                "limited_seat_count": 0,
                                "frozen_seat_count": 0,
                            },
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
                    }
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    phase25 = _readout_dict(readout, "phase25_verify_readout")
    assert phase25.get("headline") == "P2.5 验收当前先卡在本地数据覆盖"
    rows = _readout_rows(phase25, "rows")
    assert rows[0]["trader"] == "探索席位"
    assert rows[0]["headline"] == "探索席位 当前先卡在本地数据覆盖，当前不建议补 held_add"
    assert "计划覆盖=100.0%" in str(rows[0].get("note") or "")
    assert "C2对照=" not in str(rows[0].get("note") or "")


def test_extract_team_seat_readout_from_offline_eval_surfaces_explorer_c2_defer_phase25_row() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_account_exposure_summary": {
                                "same_symbol_multi_seat_count": 0,
                                "crowded_industry_count": 0,
                                "crowded_theme_count": 0,
                            },
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                                "active_seat_count": 1,
                                "limited_seat_count": 0,
                                "frozen_seat_count": 0,
                            },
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
                    }
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    phase25 = _readout_dict(readout, "phase25_verify_readout")
    rows = _readout_rows(phase25, "rows")
    assert rows[0]["trader"] == "探索席位"
    assert "C2对照=实验对照未齐：缺收益/回撤/换手完整对照" in str(rows[0].get("note") or "")
    assert "C2结论=当前可继续观察，不建议立即补 held_add" in str(rows[0].get("note") or "")


def test_extract_team_seat_readout_from_offline_eval_fail_closes_missing_phase25_business_fields() -> None:
    payload: dict[str, object] = {
        "window_end": "2026-03-07",
        "inputs": {
            "plan_diagnostics_window_end": {
                "by_trader": {
                    "default": {
                        "diagnostics": {
                            "team_account_exposure_summary": {
                                "same_symbol_multi_seat_count": 0,
                                "crowded_industry_count": 0,
                                "crowded_theme_count": 0,
                            },
                            "team_seat_budget_summary": {
                                "seat_count": 4,
                                "active_seat_count": 1,
                                "limited_seat_count": 0,
                                "frozen_seat_count": 0,
                            },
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
                            },
                        }
                    }
                }
            }
        },
    }

    out = _extract_team_seat_readout_from_offline_eval(payload)
    assert isinstance(out, dict)
    readout = _required_dict(out)
    phase25 = _readout_dict(readout, "phase25_verify_readout")
    assert phase25.get("headline") == "P2.5 证据不足，当前仅供人工复核"
    assert phase25.get("claim_boundary") == "当前缺少完整业务结论字段，不能宣称已证明更赚钱"
    assert phase25.get("next_focus") == "先补齐 headline / claim_boundary / next_focus 后，再继续业务验收"
    assert "结论字段缺失=headline/claim_boundary/next_focus" in str(phase25.get("summary_line") or "")
    rows = _readout_rows(phase25, "rows")
    assert rows[0]["headline"] == "探索席位 指标摘要缺失，当前仅供人工复核"
    assert rows[0]["note"] == "指标摘要缺失，仅供人工复核"
