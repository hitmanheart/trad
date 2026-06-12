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
        "`turnover relax only`",
        "`reason=no_upstream_buy_intent`",
        "`reserve_release`",
        "`used_for_behavior=False`",
        "`extra_gross_exposure_applied=0.0`",
        "`apply_behavior=False`",
        "`drop_soft_carry_forward_to_preserve_explicit_targets`",
        "`scale_buy`",
        "`scale_sell_regular`",
        "`forced_sell_turn`",
        "`turnover_buy_micro_blocked_symbols`",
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
        "显式退出必须完整计入 `sell_forced`，不得再被普通 `max_daily_turnover_sell` 预算按比例压缩",
        "`current_behavior_source_* / learning_intent_behavior_source_contract_review`",
    ]

    for snippet in required_snippets:
        assert snippet in doc


def test_fix_downstream_1_promotes_runtime_isolation_rerun_to_final_main_evidence() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "`2026-06-09` 修复后隔离链路的 2 年 rerun，已经产出**当前最终主证据**",
        "`snapshot_aligned + frozen-raw + runtime-isolated`",
        "`formal total_return = +25.25%`",
        "`raw total_return = +30.88%`",
        "`formal max_drawdown = -19.73%`",
        "`raw max_drawdown = -15.48%`",
        "当前 `formal` 已不能再被解释成\"少赚一点，换一点回撤保护\"",
        "当前正式路线应明显向 `raw-only` 语义靠拢",
        "不是新建 `raw-only` 正式生成器",
        "`A层：2 年 runtime-isolated rerun（当前最终主证据）`",
        "two_year_runtime_isolation_rerun_20260609",
        "`status=completed`",
        "`result_status=ok`",
        "`trading_policy_turnover_buy_budget_cap`",
        "`trading_policy_max_position_size_cap`",
        "`trading_policy_target_gross_exposure_cap`",
        "已基于新结果重新回答 `raw-only vs light formal` 的正式链取舍",
    ]

    for snippet in required_snippets:
        assert snippet in doc


def test_fix_downstream_1_records_standard_compare_temp_only_guard() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "`tools/run_light_formal_vs_raw_compare_standard.py` 自 `2026-06-09` 起新增最小硬护栏",
        "`--sandbox-parent` 只能落在 `temp/` 下",
        "`local_conflicts_warning scheduler_iofast_or_local_busy`",
        "`--fail-on-local-conflicts`",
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


def test_trading_policy_derive_params_callers_stay_within_formal_limits_and_audit_only() -> None:
    callers: list[str] = []
    for path in sorted(Path("zservices").rglob("*.py")):
        rel_path = path.as_posix()
        if rel_path == "zservices/trading/trading_policy_service.py":
            continue
        source = path.read_text(encoding="utf-8")
        if "derive_policy_params(" in source:
            callers.append(rel_path)

    assert callers == [
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py",
    ]

    effective_limits_source = Path(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_effective_limits.py"
    ).read_text(encoding="utf-8")
    assert '"target_gross_exposure_effective"' in effective_limits_source
    assert '"max_orders_per_trader_effective"' in effective_limits_source
    assert "target_position" not in effective_limits_source

    audit_source = Path("tools/audit_trading_plan_exposure.py").read_text(encoding="utf-8")
    assert "derive_policy_params(" in audit_source
    assert '"facts_only": True' in audit_source
    assert "without mutating plan files" in audit_source


def test_fix_downstream_1_records_position_sizing_and_rebalance_scheduler_apply_inventory() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "`PositionSizing / RebalanceScheduler` 正式 apply 路径已完成一轮代码事实盘点",
        "`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`",
        "`zservices/trading/trading_plan_generation_service.py::_apply_position_sizing_to_signals`",
        "`zservices/trading/position_sizing_mode_offline_compare_service.py::_write_fair_replay_position_sizing_plan`",
        "`formal_boundary.target_owner_effective=upstream_target_position`",
        "`formal_boundary.behavior_scope_effective=cap_shrink_fail_closed_only`",
        "`diagnostic_only`",
        "`zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`",
        "`apply_rebalance_scheduler()` 当前只允许在 `OrderBuilder` 内消费\"上游已治理后的安全 target_position`",
        "`target_position_source` 当前固定读成 `upstream_final_target_position`",
    ]
    for snippet in required_snippets:
        assert snippet in doc


def test_position_sizing_apply_callers_stay_within_formal_chain_wrapper_and_compare_service() -> None:
    callers: list[str] = []
    for path in sorted(Path("zservices").rglob("*.py")):
        rel_path = path.as_posix()
        source = path.read_text(encoding="utf-8")
        if "_apply_position_sizing_to_signals(" in source:
            callers.append(rel_path)

    assert callers == [
        "zservices/trading/position_sizing_mode_offline_compare_service.py",
        "zservices/trading/trading_plan_generation_service.py",
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py",
    ]

    generate_source = Path(
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py"
    ).read_text(encoding="utf-8")
    compare_source = Path("zservices/trading/position_sizing_mode_offline_compare_service.py").read_text(
        encoding="utf-8"
    )
    assert "apply_position_sizing_to_signals(" in generate_source
    assert "_write_fair_replay_position_sizing_plan" in compare_source
    assert "_apply_position_sizing_to_signals(" in compare_source


def test_rebalance_scheduler_apply_callers_stay_within_order_builder_only() -> None:
    callers: list[str] = []
    for path in sorted(Path("zservices").rglob("*.py")):
        rel_path = path.as_posix()
        if rel_path == (
            "zservices/trading/trading_plan_generation_service_modules/"
            "trading_plan_generation_service_rebalance_scheduler.py"
        ):
            continue
        source = path.read_text(encoding="utf-8")
        if "apply_rebalance_scheduler(" in source:
            callers.append(rel_path)

    assert callers == [
        "zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py"
    ]


def test_standard_light_formal_compare_entrypoint_stays_temp_only() -> None:
    source = Path("tools/run_light_formal_vs_raw_compare_standard.py").read_text(encoding="utf-8")
    required_snippets = [
        'def _validate_sandbox_parent_under_temp(',
        'def _scan_local_conflicting_processes(',
        'temp_root_abs = (Path.cwd() / "temp").resolve(strict=False)',
        'candidate_abs.relative_to(temp_root_abs)',
        'sandbox-parent 只能写到 temp/',
        'local_conflicts_warning scheduler_iofast_or_local_busy',
        '--fail-on-local-conflicts',
        'light_formal_vs_raw_compare_attribution_last.json',
        'run_light_formal_vs_raw_compare_standard attribution_done',
    ]
    forbidden_snippets = [
        'default="reports/trader_plans"',
        'default="runtime_data/accounting"',
    ]

    for snippet in required_snippets:
        assert snippet in source
    for snippet in forbidden_snippets:
        assert snippet not in source


def test_evaluation_entrypoints_lock_standard_compare_auto_attribution_readout() -> None:
    howto = Path("docs/howto/evaluation_entrypoints.md").read_text(encoding="utf-8")
    required_snippets = [
        "标准入口在 compare 成功后，默认继续自动补一份 `light_formal_vs_raw_compare_attribution_last.json`",
        "`--skip-attribution`",
        "`local_conflicts_warning scheduler_iofast_or_local_busy`",
        "`--fail-on-local-conflicts`",
        "`constraint_attribution.override_reason_summary`",
        "`constraint_attribution.surface_mismatch_summary_by_type`",
        "`upstream_target_owner_attribution`",
        "`same_source_formal_row_attribution`",
        "`raw_adapter_source_breakdown`",
        "`turnover_buy_budget_cap_local_intended_effect_summary`",
    ]
    for snippet in required_snippets:
        assert snippet in howto


def test_tools_readme_locks_standard_light_formal_compare_entry() -> None:
    readme_tools = Path("tools/readme-tools.md").read_text(encoding="utf-8")
    required_snippets = [
        "`tools/run_light_formal_vs_raw_compare_standard.py`",
        "`RAW 主脑 vs light formal 薄层` 的标准长窗 compare 包装入口",
        "local_conflicts_warning scheduler_iofast_or_local_busy",
        "`--fail-on-local-conflicts`",
        "只服务隔离研究 compare，不得写回 `reports/trader_plans/`、`runtime_data/accounting/`",
    ]
    for snippet in required_snippets:
        assert snippet in readme_tools


def test_fix_downstream_1_locks_compare_attribution_readout_set_for_final_route_decision() -> None:
    doc = Path("fix-downstream-1.md").read_text(encoding="utf-8")
    required_snippets = [
        "attribution 工具当前已经具备\"正式路线判断所需的最小读板集合\"",
        "`constraint_attribution.comparison_scope=shared_symbol_rows_only`",
        "`constraint_attribution.override_reason_summary`",
        "`constraint_attribution.surface_mismatch_summary_by_type`",
        "`upstream_target_owner_attribution`",
        "`same_source_formal_row_attribution`",
        "`raw_adapter_source_breakdown`",
        "`turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.local_alpha_trimmed_below_local`",
        "`turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.upstream_high_target_capped_but_still_above_local`",
        "后续不需要再临时补一次性脚本",
    ]
    for snippet in required_snippets:
        assert snippet in doc


def test_project_contracts_lock_trading_policy_explicit_exit_owner_boundary() -> None:
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    required_snippets = [
        "TradingPolicy explicit-exit boundary",
        "TradingPolicy explicit-exit owner/readout boundary",
        "TradingPolicy explicit-held-semantic owner/readout boundary",
        "TradingPolicy current-holdings completeness boundary",
        "TradingPolicy legacy carry-forward history boundary",
        "TradingPolicy no-signals apply boundary",
        "TradingPolicy forced-sell priority boundary",
        "must not be proportionally scaled down by the regular `max_daily_turnover_sell` budget",
        "do not force `policy_scope=global`",
        "do not fabricate a TradingPolicy `override_reason`",
        "stale positive `target_position` metadata",
        "signal_action=hold/keep",
        "seat_action_mode=held_keep",
        "signal_action=hold/keep/reduce",
        "seat_action_mode=held_keep/held_reduce",
        "upstream should emit an explicit same-day row for every current holding",
        "must not synthesize a new `policy_hold_carry_forward` owner row",
        "TradingPolicy stale-readout cleanup boundary",
        "override_reason=trading_policy_*",
        "carry_forward_age_detail",
        "actionless no-op boundary",
        "does not mean TradingPolicy decided to clear positions",
    ]
    for snippet in required_snippets:
        assert snippet in contracts


def test_project_contracts_lock_ranked_symbols_successor_trace_as_readonly_alias_only() -> None:
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    required_snippets = [
        "`deterministic_candidate_order_successor` 只是历史 candidate-order trace 名",
        "不代表今天正式 `learning_intent_behavior_source`、正式 target owner 或正式仓位 owner 仍由 successor 接管",
        "这组字段当前只表示 `ranked_symbols` 候选顺序 trace 的零行为 handoff",
        "不表示正式 `learning_intent_behavior_source` 回退到 successor",
        "当前正式 learning intent 行为来源仍按 `learning_intent_independent_producer_shadow_v1` 读",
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
        "不会把\"无新信号\"误读成账户层主动清仓",
        "显式退出必须完整计入 `diagnostics.trading_policy.effects.turnover_estimated.sell_forced`",
        "`turnover_sell_budget_behavior_boundary` 当前应读成\"普通减仓推进速度限制仍在正式行为里，但只针对 non-forced reduce\"",
        "当前 canonical `default/team` 路径里，若某只当前持仓票没有出现在 upstream 当日 signals",
        "不再由 `TradingPolicy` 自动补写 `policy_hold_carry_forward / trading_policy_hold_carry_forward_without_exit_signal`",
    ]
    contract_snippets = [
        "它当前只允许放松当日买入换手，不得新增股票、不得提高单票 `target_position`、不得抬高 `target_gross_exposure_after_policy_cash`",
        "任何非 canonical `default/team` 调用都必须 fail-closed 原样返回",
        "TradingPolicy no-signals apply boundary",
        "diagnostics.trading_policy.budgets.turnover_sell_budget_behavior_boundary",
        "slows ordinary non-forced reductions",
        "TradingPolicy current-holdings completeness boundary",
        "must not synthesize a new `policy_hold_carry_forward` owner row",
        "TradingPolicy legacy carry-forward history boundary",
    ]
    for snippet in readme_snippets:
        assert snippet in readme
    for snippet in contract_snippets:
        assert snippet in contracts


def test_readme_and_contracts_lock_effective_generation_limits_as_budget_only_boundary() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    readme_snippets = [
        "`generation_limits` / `effective_limits` 当前只允许根据 `market_env + TradingPolicy params` 推导当天总预算与下单上限",
        "`target_gross_exposure_effective / max_orders_per_trader_effective`",
        "它不得直接改单票 `target_position`",
        "也不得绕开 `apply_trading_policy` 长成第二条 formal 行为链",
    ]
    contract_snippets = [
        "Effective-generation-limits boundary",
        "`generation_limits` / `_compute_effective_generation_config_for_day()` may derive only account-level budgets",
        "`target_gross_exposure_effective` and `max_orders_per_trader_effective`",
        "must not directly rewrite symbol-level `target_position`",
        "must not become a second formal target-owner path that bypasses `apply_trading_policy`",
    ]
    for snippet in readme_snippets:
        assert snippet in readme
    for snippet in contract_snippets:
        assert snippet in contracts


def test_readme_and_contracts_lock_market_env_weight_policy_current_default_to_shadow() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    config_text = Path("config/config.json").read_text(encoding="utf-8")

    readme_snippets = [
        "`config/config.json` 当前已设置为 `shadow`",
        "`apply` 当前只保留为显式候选/历史发布语义",
    ]
    contract_snippets = [
        "当前正式默认配置已降回 `shadow`",
        "当前正式默认并未放行 `market_env_trader_weight_policy` 权重 apply",
        "`config/config.json::trading_plan_generation.market_env_weight_policy_mode = shadow`",
    ]
    forbidden_contract_snippets = [
        "`market_env_weight_policy_mode=apply` 可作为 SSOT 默认权重发布入口",
        "并已放行默认 `market_env_trader_weight_policy` 权重 apply",
        "`config/config.json::trading_plan_generation.market_env_weight_policy_mode = apply`",
    ]

    for snippet in readme_snippets:
        assert snippet in readme
    for snippet in contract_snippets:
        assert snippet in contracts
    for snippet in forbidden_contract_snippets:
        assert snippet not in contracts

    assert '"market_env_weight_policy_mode": "shadow"' in config_text


def test_position_sizing_formal_default_stays_market_regime_overlay_in_docs_and_service_headers() -> None:
    readme = Path("README.md").read_text(encoding="utf-8")
    contracts = Path("docs/architecture/PROJECT_CONTRACTS.md").read_text(encoding="utf-8")
    governance = Path("docs/architecture/POSITION_GOVERNANCE.md").read_text(encoding="utf-8")
    mode_policy_service = Path("zservices/trading/position_sizing_mode_policy_service.py").read_text(
        encoding="utf-8"
    )

    required_readme_snippets = [
        "PositionSizing 正式默认单票仓位模式切到 `market_regime_position_overlay_v1`",
        "Bayes/Kelly 当前保留为研究/对比链，不再静默接管正式仓位",
    ]
    required_contract_snippets = [
        "当前正式默认配置并不是 `auto/Bayes`",
        "`config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1`",
    ]
    required_governance_snippets = [
        "当前正式默认配置：",
        "`config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1`",
        "`auto/Bayes` 仍属于需要显式请求或未来重新签出的受治理模式",
    ]
    required_service_snippets = [
        "当前正式默认配置仍以 `market_regime_position_overlay_v1` 为准",
        "供治理读板、周评审和 `mode_requested=auto` 的显式请求读取",
    ]
    forbidden_snippets = [
        "第 3 层默认按 `position_sizing.mode_requested=auto` 走 Bayes-Kelly",
        "`config/config.json::trading_plan_generation.position_sizing.mode_requested=auto`",
        "当前正式默认已是 auto/Bayes",
        "当前正式默认就是 auto/Bayes",
    ]

    for snippet in required_readme_snippets:
        assert snippet in readme
    for snippet in required_contract_snippets:
        assert snippet in contracts
    for snippet in required_governance_snippets:
        assert snippet in governance
    for snippet in required_service_snippets:
        assert snippet in mode_policy_service
    for snippet in forbidden_snippets:
        assert snippet not in readme
        assert snippet not in contracts
        assert snippet not in governance
        assert snippet not in mode_policy_service


def test_trading_policy_formal_override_reason_inventory_stays_within_light_formal_boundary() -> None:
    source = Path("zservices/trading/trading_policy_service.py").read_text(encoding="utf-8")

    required_reason_assignments = [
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
        'cash_deployment_diag["reason"] = "no_upstream_buy_intent"',
        '"extra_gross_exposure_applied": 0.0',
        '"used_for_behavior": False',
        '"drop_soft_carry_forward_to_preserve_explicit_targets"',
        "scale_buy",
        "scale_sell_regular",
        "forced_sell_turn",
        "turnover_buy_micro_blocked_symbols",
        'out_diag["budgets"]["turnover_sell_budget_behavior_boundary"] = {',
        '"ordinary_non_forced_reduce_pacing_only"',
        '"forced_sell_budget_bypassed": True',
        '"behavior_scope": "ordinary_non_forced_reductions_only"',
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
