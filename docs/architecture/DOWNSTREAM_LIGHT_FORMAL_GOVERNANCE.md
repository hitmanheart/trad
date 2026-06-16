# 文件路径：docs/architecture/DOWNSTREAM_LIGHT_FORMAL_GOVERNANCE.md
# 文件名：DOWNSTREAM_LIGHT_FORMAL_GOVERNANCE.md
# 文件职责：沉淀 downstream / light formal 的当前正式边界、唯一主链清单、标准 compare 入口和已冻结事项，替代历史长文作为当前正式专项入口。

# downstream / light formal 正式治理入口

## 0. 当前状态

- `downstream` 治理当前已完成收口。
- 当前正式读法固定为：尊重 `RAW` 主脑输出，`formal downstream` 只保留最必要的预算、风险、执行保护。
- 当前不再继续扩张第二套正式行为主链，不再把研究 compare 结果直接翻译成新的正式生成器。
- 当前 downstream / light formal 收口目标已可以视为完成；后续只保留正式运行观察、只读归因和必要的回归保护。

## 1. 唯一正式主链与模块清单

- 正式唯一主链入口仍是：
  - `zservices/trading/trading_plan_generation_service.py`
- downstream / light formal 当前保留的真实模块清单：
  - `zservices/trading/trading_plan_generation_service.py`
  - `zservices/trading/trading_policy_service.py`
  - `zservices/trading/team_seat_budget_snapshot_service.py`
  - `zservices/trading/team_account_exposure_service.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate_plan_inputs.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_position_sizing.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_rebalance_scheduler.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_evidence_snapshot.py`
- 禁止新建第二套正式主链，例如：
  - `zservices/trading/raw_trading_plan_generation_service.py`
  - `zservices/trading/light_formal_plan_mainline.py`

## 2. 总体边界

- 当前正式路线应明显向 `raw-only` 语义靠拢。
- 但这不表示新建 `raw-only` 正式生成器。
- 不是新建 `raw-only` 正式生成器。
- 当前正式口径是：在现有唯一正式主链里，把 `formal` 收窄成可解释、可审计、可回放的薄层。
- 当前 `formal` 已不能再被解释成“少赚一点，换一点回撤保护”时，优先动作是继续收窄旧的 `formal` 改写位，而不是复制一条新主链。

## 3. TradingPolicy 正式 apply 边界

- TradingPolicy 正式 apply 路径第一轮盘点已完成。
- TradingPolicy 正式 apply 路径第三遍复核已完成。
- TradingPolicy 正式 apply 路径第四遍复核（2026-06-09）已完成。
- 当前 `TradingPolicy` 保留职责分类只允许落在：
  - `executability / historical compatibility bridge`
  - `hard risk`
  - `budget / executability`
- 职责分类：`executability / historical compatibility bridge`
- 职责分类：`hard risk`
- 职责分类：`budget / executability`
- 当前保留的历史兼容原因码：
  - `trading_policy_hold_carry_forward_without_exit_signal`
- 当前固定读法：
  - `no_signals = 当天没有可执行的新计划动作`
  - 不是 `TradingPolicy` 替 RAW 下了清仓判断
  - `diagnostics-only / readback`
  - `historical compatibility bridge / executability`
- 当前 `idle_cash_deployment` 只允许放宽 `max_daily_turnover_buy_effective`
  - `idle_cash_deployment` 当前只允许放宽 `max_daily_turnover_buy_effective`
  - `turnover relax only`
  - `reason=no_upstream_buy_intent`
  - `reserve_release`
  - `used_for_behavior=False`
  - `extra_gross_exposure_applied=0.0`
  - `apply_behavior=False`
- 正式显式退出边界：
  - `RAW` 的显式退出语义（如 `signal_action=sell` 或持仓票 `target_position=0`）当前仍由 upstream 自己持有 owner
  - 当上游已经给出 `signal_action=sell` 时，即使同一行还残留旧的正仓 `target_position` 元数据，显式退出必须完整计入 `sell_forced`，不得再被普通 `max_daily_turnover_sell` 预算按比例压缩
  - `current_behavior_source_* / learning_intent_behavior_source_contract_review`
- 已退回只读/诊断的行为：
  - `drop_soft_carry_forward_to_preserve_explicit_targets`
  - `scale_buy`
  - `scale_sell_regular`
  - `forced_sell_turn`
  - `turnover_buy_micro_blocked_symbols`

## 4. 下一刀只读优先级与当前冻结项

- 下一刀最值得继续只读审计的正式行为仍是：
  - `trading_policy_turnover_buy_budget_cap`
- `turnover_buy_budget_cap` 第三遍只读深挖当前结论：
  - `516` 条在冻结 `raw_root` 中同日同 symbol 直接缺席
  - `40` 条在冻结 `raw_root` 中同日同 symbol 仍存在
  - `turnover_buy_budget_cap_source_formal_alignment`
  - `turnover_buy_budget_cap_local_intended_effect_summary`
  - `focus_effects.local_alpha_trimmed_below_local`
  - `focus_effects.upstream_high_target_capped_but_still_above_local`
  - `formal_only_symbol` 恰好也是 `trading_policy_turnover_buy_budget_cap`
  - 这类统计当前只留在 `surface_mismatch` 统计里
  - `constraint_attribution.override_reason_summary`
  - `unique_day_win_counts`
  - `"source_formal_missing": 516`
  - `"raw_equals_source_formal_local_intended": 35`
  - `"raw_equals_source_formal_policy_original": 5`
- 还不足以支持：
  - `现在就直接删/改 turnover_buy_budget_cap 正式 apply`

## 5. PositionSizing / RebalanceScheduler 正式边界

- `PositionSizing / RebalanceScheduler` 正式 apply 路径已完成一轮代码事实盘点。
- 当前正式 apply 盘点锚点：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py::_apply_position_sizing_and_exit_policy_to_canonical_default_team_signals`
  - `zservices/trading/trading_plan_generation_service.py::_apply_position_sizing_to_signals`
  - `zservices/trading/position_sizing_mode_offline_compare_service.py::_write_fair_replay_position_sizing_plan`
- 当前正式边界：
  - `formal_boundary.target_owner_effective=upstream_target_position`
  - `formal_boundary.behavior_scope_effective=cap_shrink_fail_closed_only`
  - `diagnostic_only`
- `OrderBuilder / RebalanceScheduler` 读法固定为：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_order_builder.py`
  - `apply_rebalance_scheduler()` 当前只允许在 `OrderBuilder` 内消费"上游已治理后的安全 target_position`
  - `target_position_source` 当前固定读成 `upstream_final_target_position`

## 6. compare 主证据与标准入口

- `2026-06-09` 修复后隔离链路的 2 年 rerun，已经产出**当前最终主证据**。
- 当前正式路线判断必须基于：
  - `A层：2 年 runtime-isolated rerun（当前最终主证据）`
  - `snapshot_aligned + frozen-raw + runtime-isolated`
  - `two_year_runtime_isolation_rerun_20260609`
  - `status=completed`
  - `result_status=ok`
- 当前主结论读法：
  - `formal total_return = +25.25%`
  - `raw total_return = +30.88%`
  - `formal max_drawdown = -19.73%`
  - `raw max_drawdown = -15.48%`
  - 当前 `formal` 已不能再被解释成"少赚一点，换一点回撤保护"
- 当前归因主因仍集中在：
  - `trading_policy_turnover_buy_budget_cap`
  - `trading_policy_max_position_size_cap`
  - `trading_policy_target_gross_exposure_cap`
- 当前已基于新结果重新回答 `raw-only vs light formal` 的正式链取舍。

## 7. 标准 compare 入口的 temp-only 纪律

- `tools/run_light_formal_vs_raw_compare_standard.py` 自 `2026-06-09` 起新增最小硬护栏。
- 固定要求：
  - `--sandbox-parent` 只能落在 `temp/` 下
  - `local_conflicts_warning scheduler_iofast_or_local_busy`
  - `--fail-on-local-conflicts`
- 目的：
  - 避免误把 2 年对比产物写进正式计划或正式账本目录
- 当前 attribution 读板集合已可直接支撑路线判断：
  - attribution 工具当前已经具备"正式路线判断所需的最小读板集合"
  - `constraint_attribution.comparison_scope=shared_symbol_rows_only`
  - `constraint_attribution.override_reason_summary`
  - `constraint_attribution.surface_mismatch_summary_by_type`
  - `upstream_target_owner_attribution`
  - `same_source_formal_row_attribution`
  - `raw_adapter_source_breakdown`
  - `turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.local_alpha_trimmed_below_local`
  - `turnover_buy_budget_cap_local_intended_effect_summary.focus_effects.upstream_high_target_capped_but_still_above_local`
  - 后续不需要再临时补一次性脚本

## 8. 当前完成判定

- downstream / light formal 的正式边界收口与测试保护，当前已基本到位。
- 当前这条治理收口目标已经可以标记完成。
- downstream 后续策略：
  - 只保留正式运行观察
  - 只保留必要的回归保护
  - 若未来重开，必须按新的业务假设单独立题
