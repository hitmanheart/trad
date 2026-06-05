"""
文件路径：tests/unit/zservices/test_downstream_module_inventory_guard.py
文件名：test_downstream_module_inventory_guard.py
文件职责：
- 保护 fix-downstream-1 的真实模块清单与正式单主链约束；
- 防止后续实现再次长出第二套 formal mainline 或把方案写成只剩抽象口号。
"""

from __future__ import annotations

from pathlib import Path


def test_fix_downstream_1_real_module_inventory_points_to_existing_files() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_paths = [
        "zservices/trading/trading_plan_generation_service.py",
        "zservices/trading/trading_policy_service.py",
        "zservices/trading/team_seat_budget_snapshot_service.py",
        "zservices/trading/team_account_exposure_service.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py",
    ]

    for rel_path in required_paths:
        assert rel_path in doc
        assert Path(rel_path).exists()


def test_fix_downstream_1_forbids_second_formal_mainline_files() -> None:
    assert Path("zservices/trading/trading_plan_generation_service.py").exists()
    assert not Path("zservices/trading/raw_trading_plan_generation_service.py").exists()
    assert not Path("zservices/trading/light_formal_plan_mainline.py").exists()


def test_trading_policy_formal_override_reason_inventory_stays_within_light_formal_boundary() -> None:
    source = Path("zservices/trading/trading_policy_service.py").read_text(encoding="utf-8")

    required_reason_assignments = [
        'base["override_reason"] = "trading_policy_hold_carry_forward_without_exit_signal"',
        'base["override_reason"] = "trading_policy_stop_loss_enforced"',
        'base["override_reason"] = "trading_policy_max_position_size_cap"',
        'base["override_reason"] = "trading_policy_target_gross_exposure_cap"',
        'base["override_reason"] = "trading_policy_turnover_buy_budget_cap"',
        'base["override_reason"] = "trading_policy_turnover_sell_budget_cap"',
        'base["override_reason"] = "trading_policy_target_zeroed"',
        'base["override_reason"] = "trading_policy_reason_unclassified_reduced"',
        'base["override_reason"] = "trading_policy_reason_unclassified_raised"',
    ]
    forbidden_legacy_assignments = [
        'base["override_reason"] = "trading_policy_target_reduced"',
        'base["override_reason"] = "trading_policy_target_raised"',
        'base["override_reason"] = "entry_threshold_reject"',
        'base["override_reason"] = "take_profit_ladder"',
        'base["override_reason"] = "reserve_release_extra_gross_exposure_by_risk"',
        'base["override_reason"] = "exposure_entry_score_curve_by_risk"',
    ]

    for snippet in required_reason_assignments:
        assert snippet in source
    for snippet in forbidden_legacy_assignments:
        assert snippet not in source


def test_trading_policy_formal_behavior_inventory_stays_light_formal_only() -> None:
    source = Path("zservices/trading/trading_policy_service.py").read_text(encoding="utf-8")

    required_light_formal_guards = [
        '"status": "diagnostic_only"',
        '"reason": "formal_behavior_retired"',
        'out_diag["thresholds"]["entry_threshold_behavior"] = {',
        'out_diag["thresholds"]["take_profit_ladder_behavior"] = {',
        'out_diag["budgets"]["reserve_release"] = dict(reserve_release_diag)',
        'out_diag["budgets"]["exposure_entry_score_curve"] = dict(exposure_curve_diag)',
        "apply_behavior=False",
        'out_diag[CONTINUATION_POLICY_DIAGNOSTIC_KEY] = dict(continuation_policy_v1)',
    ]
    required_live_formal_behaviors = [
        'base["override_reason"] = "trading_policy_stop_loss_enforced"',
        'base["override_reason"] = "trading_policy_max_position_size_cap"',
        'base["override_reason"] = "trading_policy_target_gross_exposure_cap"',
        'base["override_reason"] = "trading_policy_turnover_buy_budget_cap"',
        'base["override_reason"] = "trading_policy_turnover_sell_budget_cap"',
        'out_diag["budgets"]["idle_cash_deployment"] = dict(cash_deployment_diag)',
    ]
    forbidden_formal_behavior_signals = [
        '"entry_threshold_reject"',
        '"take_profit_ladder_applied"',
        '"reserve_release_extra_gross_exposure_applied"',
        '"exposure_entry_score_curve_applied_formal"',
    ]

    for snippet in required_light_formal_guards:
        assert snippet in source
    for snippet in required_live_formal_behaviors:
        assert snippet in source
    for snippet in forbidden_formal_behavior_signals:
        assert snippet not in source
