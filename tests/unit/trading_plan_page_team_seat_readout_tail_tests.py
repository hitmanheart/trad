"""
文件路径：tests/unit/trading_plan_page_team_seat_readout_tail_tests.py
文件名：trading_plan_page_team_seat_readout_tail_tests.py
文件职责：承接 trading_plan_page_team_seat_readout 的尾部卖出/减仓/Phase25 场景测试，降低主测试文件长度。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest

from zui.pages.trading_plan_page import (
    _build_explicit_sell_readout,
    _build_phase25_verify_readout,
    _build_reduce_readout,
    _build_seat_state_snapshot_readout,
    _build_signal_observation_brief,
    _build_signal_top_line,
    _build_single_trader_seat_state_action_readout,
    _build_team_trader_held_add_summary_line,
    _build_team_trader_held_reasoning_alert_summary_line,
    _build_team_trader_held_reasoning_comparison_rows,
    _build_team_trader_held_reasoning_comparison_summary_line,
    _build_team_trader_seat_state_action_evidence_rows,
)


@pytest.fixture(autouse=True)
def _isolate_stock_name_catalog(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Keep text-rule tests independent from the local stock-name catalog."""
    monkeypatch.chdir(tmp_path)


def _required_mapping_rows(value: object, key: str = "rows") -> list[Mapping[str, object]]:
    assert isinstance(value, Mapping)
    rows = value.get(key)
    assert isinstance(rows, list)
    typed_rows: list[Mapping[str, object]] = []
    for row in rows:
        assert isinstance(row, Mapping)
        typed_rows.append(row)
    return typed_rows


def _as_json_dict(value: Mapping[str, object]) -> dict[str, object]:
    return dict(value)


def _as_json_rows(value: Sequence[Mapping[str, object]]) -> list[dict[str, object]]:
    return [dict(row) for row in value]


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

    out = _build_explicit_sell_readout(
        signals=signals,
        diagnostics=_as_json_dict(diagnostics),
        orders=_as_json_rows(orders),
    )
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "显式卖出 1 条；已落卖单 1 条；直通清仓 1 条；原因=显式卖出已真正落成卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
    )
    assert out.get("with_order_count") == 1
    assert out.get("no_order_count") == 0
    assert out.get("bypass_count") == 1
    rows = _required_mapping_rows(out)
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

    out = _build_explicit_sell_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落单"
    rows = _required_mapping_rows(out)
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

    out = _build_explicit_sell_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；直通清仓 1 条；原因=缺少价格，今天无法生成卖单"
    rows = _required_mapping_rows(out)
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

    out = _build_explicit_sell_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 0 条；未落卖单 1 条；直通清仓 1 条；原因=执行层今天没有形成卖单，请继续检查订单转换摘要"
    rows = _required_mapping_rows(out)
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

    out = _build_reduce_readout(
        signals=signals,
        diagnostics=_as_json_dict(diagnostics),
        orders=_as_json_rows(orders),
    )
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "减仓信号 1 条；已落减仓卖单 1 条；学习意图=000005.SZ->3.0%；原因=减仓信号已真正落成卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码4 / 仓位5）｜齐日=20260311"
    )
    assert out.get("with_order_count") == 1
    assert out.get("no_order_count") == 0
    rows = _required_mapping_rows(out)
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

    out = _build_reduce_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == (
        "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000006.SZ->3.0%；"
        "原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单；"
        "输入配方=d1_observation_v1（d1_observation_v1 / 板块7 / 筹码0 / 仓位5）｜齐日=20260311"
    )
    rows = _required_mapping_rows(out)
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
                "assigned_signal_count": 3,
                "approved_buying_power": 6000.0,
                "deployable_cash": 12345.67,
                "committed_capital": 45678.9,
                "constraints_applied": ["industry_crowding"],
                "performance_evidence_status": "ok",
                "positions_summary": {"symbol_count": 2, "sellable_symbol_count": 1, "locked_symbol_count": 1},
                "evidence_source_summary": {
                    "account_snapshot_status": "ok",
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
    rows = _required_mapping_rows(out)
    assert rows[0]["trader"] == "稳健席位"
    assert rows[0]["assigned_signals"] == 3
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
    held_rows = _required_mapping_rows(out, "held_reasoning_rows")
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

    out = _build_reduce_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000007.SZ->3.0%；原因=存在显式卖出信号，但今天只有部分真正落成卖单"
    rows = _required_mapping_rows(out)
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

    out = _build_reduce_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert "学习意图=000007.SZ" not in str(out.get("summary_line") or "")
    rows = _required_mapping_rows(out)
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

    out = _build_explicit_sell_readout(
        signals=signals,
        diagnostics=_as_json_dict(diagnostics),
        orders=_as_json_rows(orders),
    )
    assert isinstance(out, dict)
    assert out.get("summary_line") == "显式卖出 1 条；已落卖单 1 条；直通清仓 1 条；原因=显式卖出已真正落成卖单"
    rows = _required_mapping_rows(out)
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

    out = _build_reduce_readout(signals=signals, diagnostics=_as_json_dict(diagnostics), orders=[])
    assert isinstance(out, dict)
    assert out.get("summary_line") == "减仓信号 1 条；已落减仓卖单 0 条；未落减仓卖单 1 条；学习意图=000010.SZ->2.0%；原因=当前仍按日内分批推进，今天可能因 A 股一手凑整未落减仓卖单"
    rows = _required_mapping_rows(out)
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

    out = _build_phase25_verify_readout(_as_json_dict(diagnostics))
    assert isinstance(out, dict)
    assert "跑赢基准=0/4" in str(out.get("summary_line") or "")
    rows = _required_mapping_rows(out)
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

    out = _build_phase25_verify_readout(_as_json_dict(diagnostics))
    rows = _required_mapping_rows(out)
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

    out = _build_phase25_verify_readout(_as_json_dict(diagnostics))
    rows = _required_mapping_rows(out)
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

    out = _build_phase25_verify_readout(_as_json_dict(diagnostics))
    assert isinstance(out, dict)
    assert out.get("headline") == "P2.5 证据不足，当前仅供人工复核"
    assert out.get("claim_boundary") == "当前缺少完整业务结论字段，不能宣称已证明更赚钱"
    assert out.get("next_focus") == "先补齐 headline / claim_boundary / next_focus 后，再继续业务验收"
    assert "结论字段缺失=headline/claim_boundary/next_focus" in str(out.get("summary_line") or "")
    rows = _required_mapping_rows(out)
    assert rows[0]["headline"] == "探索席位 指标摘要缺失，当前仅供人工复核"
    assert rows[0]["note"] == "指标摘要缺失，仅供人工复核"
