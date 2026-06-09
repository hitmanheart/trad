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


def test_fix_downstream_1_records_trading_policy_apply_path_inventory() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "TradingPolicy 正式 apply 路径第一轮盘点已完成",
        "trading_plan_generation_service_generate.py::_apply_trading_policy_to_canonical_default_team_signals",
        "zservices/trading/trading_plan_offline_evaluation_service.py",
        "zui/pages/trading_plan_page_modules/trading_plan_page_display_adapters.py",
        "tools/diagnostics/analyze_continuation_shadow_held_windows.py",
        "trading_policy_hold_carry_forward_without_exit_signal",
        "职责分类：`executability / historical compatibility bridge`",
        "职责分类：`hard risk`",
        "职责分类：`budget / executability`",
        "TradingPolicy 正式 apply 路径第三遍复核已完成",
        "TradingPolicy 正式 apply 路径第四遍复核（2026-06-09）",
        "`no_signals = 当天没有可执行的新计划动作`",
        "不是 `TradingPolicy` 替 RAW 下了清仓判断",
        "`diagnostics-only / readback`",
        "`historical compatibility bridge / executability`",
        "idle_cash_deployment` 当前只允许放宽 `max_daily_turnover_buy_effective`",
        "下一刀最值得继续只读审计的正式行为仍是：",
        "`trading_policy_turnover_buy_budget_cap`",
        "turnover_buy_budget_cap` 第三遍只读深挖",
        "`516` 条在冻结 `raw_root` 中同日同 symbol 直接缺席",
        "`40` 条在冻结 `raw_root` 中同日同 symbol 仍存在",
        "turnover_buy_budget_cap_source_formal_alignment",
        "turnover_buy_budget_cap_local_intended_effect_summary",
        "`focus_effects.local_alpha_trimmed_below_local`",
        "`focus_effects.upstream_high_target_capped_but_still_above_local`",
        "`formal_only_symbol` 恰好也是 `trading_policy_turnover_buy_budget_cap`",
        "只留在 `surface_mismatch` 统计里",
        "`constraint_attribution.override_reason_summary`",
        "`unique_day_win_counts`",
        "\"source_formal_missing\": 516",
        "\"raw_equals_source_formal_local_intended\": 35",
        "\"raw_equals_source_formal_policy_original\": 5",
        "还不足以支持：",
        "`现在就直接删/改 turnover_buy_budget_cap 正式 apply`",
        "`RAW` 的显式退出语义（如 `signal_action=sell` 或持仓票 `target_position=0`）当前仍由 upstream 自己持有 owner",
        "当上游已经给出 `signal_action=sell` 时，即使同一行还残留旧的正仓 `target_position` 元数据",
        "`current_behavior_source_* / learning_intent_behavior_source_contract_review`",
    ]

    for snippet in required_snippets:
        assert snippet in doc


def test_fix_downstream_1_keeps_two_year_compare_as_directional_until_runtime_isolation_rerun() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "`2026-06-08` 那组 2 年 `same-raw + snapshot_aligned` 结果，当前仍可作为**方向性证据**",
        "但它**不再能直接当最终定案主证据**",
        "production_aligned_replay` 改为优先读隔离 `generated_plan_root/runtime_data`",
        "`offline_eval_future_window_end`",
        "`weights_future_window_end`",
        "必须用**修复后的隔离链路**重跑同窗 2 年 compare",
        "`A层：2 年 strict same-raw + snapshot_aligned（当前方向性主证据，待修复链路重跑确认）`",
        "`[进行中]` 修复后 2 年隔离主 compare 仍未重跑完成",
        "`temp/light_formal_vs_raw_compare/2026-05-29_2026-06-02_smoke_runtime_isolation_20260609`",
        "`tools/run_light_formal_vs_raw_compare_standard.py -> temp sandbox -> round1/round2 隔离 runtime -> compare -> attribution` 这条修复后链路",
        "`production_aligned_replay` 的默认对齐语义已收回到 `historical-baseline`",
        "two_year_runtime_isolation_rerun_20260609",
        "`--resume-mode continue_partial`",
        "当前通过标准：",
        "必须重新产出 `raw_intent_vs_formal_long_window_compare_last.json`",
        "必须基于新结果重新回答 `raw-only vs light formal` 的正式链取舍",
    ]

    for snippet in required_snippets:
        assert snippet in doc


def test_fix_downstream_1_records_standard_compare_temp_only_guard() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "`tools/run_light_formal_vs_raw_compare_standard.py` 自 `2026-06-09` 起新增最小硬护栏",
        "`--sandbox-parent` 只能落在 `temp/` 下",
        "避免误把 2 年对比产物写进正式计划或正式账本目录",
    ]
    for snippet in required_snippets:
        assert snippet in doc


def test_trading_policy_apply_callers_stay_within_single_formal_chain_and_offline_eval() -> None:
    callers: list[str] = []
    for path in sorted(Path("zservices").rglob("*.py")):
        rel_path = path.as_posix()
        if rel_path == "zservices/trading/trading_policy_service.py":
            continue
        source = path.read_text(encoding="utf-8")
        if "apply_trading_policy(" in source:
            callers.append(rel_path)

    assert callers == [
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py",
        "zservices/trading/trading_plan_offline_evaluation_service.py",
    ]

    generate_source = Path(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py"
    ).read_text(encoding="utf-8")
    offline_eval_source = Path("zservices/trading/trading_plan_offline_evaluation_service.py").read_text(
        encoding="utf-8"
    )
    assert 'plan_context="default_team_canonical"' in generate_source
    assert 'plan_context="default_team_canonical"' in offline_eval_source


def test_standard_light_formal_compare_entrypoint_stays_temp_only() -> None:
    source = Path("tools/run_light_formal_vs_raw_compare_standard.py").read_text(encoding="utf-8")
    required_snippets = [
        'def _validate_sandbox_parent_under_temp(',
        'temp_root_abs = (Path.cwd() / "temp").resolve(strict=False)',
        'candidate_abs.relative_to(temp_root_abs)',
        'sandbox-parent 只能写到 temp/',
    ]
    forbidden_snippets = [
        'default="reports/trader_plans"',
        'default="runtime_data/accounting"',
    ]

    for snippet in required_snippets:
        assert snippet in source
    for snippet in forbidden_snippets:
        assert snippet not in source


def test_project_contracts_lock_trading_policy_explicit_exit_owner_boundary() -> None:
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    required_snippets = [
        "TradingPolicy explicit-exit boundary",
        "TradingPolicy explicit-exit owner/readout boundary",
        "TradingPolicy no-signals apply boundary",
        "do not force `policy_scope=global`",
        "do not fabricate a TradingPolicy `override_reason`",
        "stale positive `target_position` metadata",
        "actionless no-op boundary",
        "does not mean TradingPolicy decided to clear positions",
    ]
    for snippet in required_snippets:
        assert snippet in contracts


def test_project_contracts_and_howto_lock_production_replay_default_alignment_mode() -> None:
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    howto = Path("docs/howto/evaluation_entrypoints.md").read_text(encoding="utf-8")
    contract_snippets = [
        "`production_aligned_replay` 默认 `alignment_mode=historical-baseline`",
        "只有显式请求 `alignment_mode=formal-current` 时",
        "`historical_artifacts_only` 默认可以直接读取历史真实计划证据",
    ]
    howto_snippets = [
        "默认 `alignment_mode=historical-baseline`；",
        "只有显式要求 `alignment_mode=formal-current` 时，`historical_artifacts_only` 才会被拦下",
    ]
    for snippet in contract_snippets:
        assert snippet in contracts
    for snippet in howto_snippets:
        assert snippet in howto


def test_readme_and_contracts_lock_idle_cash_deployment_as_budget_only_boundary() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    readme_snippets = [
        "它当前只允许放宽 `buy_cap_effective`",
        "不得新增股票、不得挑票、不得把任何 symbol 的正式 `target_position` 抬到超过 upstream target",
        "TradingPolicy 正式 apply 调用边界：当前只允许作用在 canonical `default/team` 正式计划与离线评估回放",
        "非 `default/team` 调用必须 `fail-closed` 原样返回",
        "不会把“无新信号”误读成账户层主动清仓",
    ]
    contract_snippets = [
        "它当前只允许放松当日买入换手，不得新增股票、不得提高单票 `target_position`、不得抬高 `target_gross_exposure_after_policy_cash`",
        "任何非 canonical `default/team` 调用都必须 fail-closed 原样返回",
        "TradingPolicy no-signals apply boundary",
    ]
    for snippet in readme_snippets:
        assert snippet in readme
    for snippet in contract_snippets:
        assert snippet in contracts


def test_trading_policy_formal_override_reason_inventory_stays_within_light_formal_boundary() -> None:
    source = Path("zservices/trading/trading_policy_service.py").read_text(encoding="utf-8")

    required_reason_assignments = [
        'base["override_reason"] = "trading_policy_hold_carry_forward_without_exit_signal"',
        'base["override_reason"] = "trading_policy_stop_loss_enforced"',
        'base["override_reason"] = "trading_policy_max_position_size_cap"',
        'base["override_reason"] = "trading_policy_target_gross_exposure_cap"',
        'base["override_reason"] = "trading_policy_turnover_buy_budget_cap"',
        'base["override_reason"] = "trading_policy_turnover_sell_budget_cap"',
        'base["override_reason"] = "trading_policy_reason_unclassified_reduced"',
        'base["override_reason"] = "trading_policy_reason_unclassified_raised"',
    ]
    forbidden_legacy_assignments = [
        'base["override_reason"] = "trading_policy_target_reduced"',
        'base["override_reason"] = "trading_policy_target_raised"',
        'base["override_reason"] = "trading_policy_target_zeroed"',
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
        "_FORMAL_TRADING_POLICY_PLAN_CONTEXT_ALIASES = {",
        'out_diag["formal_boundary"] = {',
        'out_diag["reason"] = "unsupported_plan_context_formal_boundary"',
        'out_diag["no_behavior_change"] = True',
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


def test_trading_policy_continuation_legacy_alias_stays_history_read_only() -> None:
    source = Path("zservices/trading/trading_policy_service.py").read_text(encoding="utf-8")
    required_snippets = [
        '"history_read_compatibility": {',
        '"legacy_top_level_alias": CONTINUATION_POLICY_LEGACY_DIAGNOSTIC_KEY',
        '"legacy_top_level_alias_new_write_stopped": True',
        '"history_read_scope": "historical_plan_readback_only"',
    ]
    forbidden_snippets = [
        '"legacy_schema_version":',
        '"legacy_diagnostic_key":',
    ]

    for snippet in required_snippets:
        assert snippet in source
    for snippet in forbidden_snippets:
        assert snippet not in source


def test_learning_intent_behavior_source_write_boundary_stays_split_between_formal_and_candidate_paths() -> None:
    rl_serving_source = Path(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py"
    ).read_text(encoding="utf-8")
    rebalance_source = Path(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py"
    ).read_text(encoding="utf-8")

    required_formal_snippets = [
        '"learning_intent_behavior_source": _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE',
        'signals[sym]["learning_intent_behavior_source"] = _INDEPENDENT_LEARNING_INTENT_BEHAVIOR_SOURCE',
    ]
    forbidden_formal_snippets = [
        '"learning_intent_behavior_source": "learning_intent_successor_v1"',
        'signals[sym]["learning_intent_behavior_source"] = "learning_intent_successor_v1"',
    ]
    required_candidate_snippets = [
        'str(sym): {**dict(sig), "learning_intent_behavior_source": "learning_intent_successor_v1"}',
        'row["learning_intent_behavior_source"] = "learning_intent_successor_v1"',
    ]

    for snippet in required_formal_snippets:
        assert snippet in rl_serving_source
    for snippet in forbidden_formal_snippets:
        assert snippet not in rl_serving_source
    for snippet in required_candidate_snippets:
        assert snippet in rebalance_source
