"""
文件路径：tests/unit/test_trade_switches_page_copy.py
文件名：test_trade_switches_page_copy.py
文件职责：保护交易开关页的关键口径文案，避免 UI 再把“信号融合开关”误讲成“最终仓位/最终预算/最终收益开关”。
"""

from __future__ import annotations

from zui.pages.trade_switches_page import _build_switch_rows


def test_market_env_weight_policy_copy_explains_scope_not_final_position() -> None:
    rows = _build_switch_rows(raw_cfg={})
    target = next(r for r in rows if r.switch_id == "trading_plan_generation.market_env_weight_policy_mode")

    assert "default/team 的信号融合" in target.effect
    assert "不直接等于最终仓位/席位预算" in target.effect
    assert "当前生产固定路线=apply" in target.notes
    assert "仅保留给离线回放/测试对照" in target.notes
    assert "长期是否变差" in target.notes


def test_local_market_preflight_copy_marks_fixed_production_guardrail() -> None:
    rows = _build_switch_rows(raw_cfg={})
    target = next(r for r in rows if r.switch_id == "trading_plan_generation.enable_local_market_data_preflight")

    assert "缺数据/短历史过多时 fail-fast" in target.effect
    assert "当前生产固定路线=True" in target.notes
    assert "不建议关闭" in target.notes
