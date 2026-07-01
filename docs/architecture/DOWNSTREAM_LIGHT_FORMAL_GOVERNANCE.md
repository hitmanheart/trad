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

## 9. 出货风险 T/S/R/D 四轨边界

### 9.1 当前状态矩阵

| 轨道 | 当前状态 | 保留原因 | 后续治理判断 |
| --- | --- | --- | --- |
| `T轨` | 受控在用 | 有 `distribution_t_track_pre_open_adjustment`、`TRADER_PLAN_EXPORT` 显式 metadata、交易计划 UI 和回归测试保护 | 不退役；只允许继续压缩文档与保持护栏 |
| `D轨` | 已退役归档 | 已从 Phase 5 活跃门槛、RL research 主页面、人工审核待办、trading_plan_brief、review_case_pack、promotion review 降级，并已删除 D轨 producer / backfill / formal pre-review 实现与专属测试 | 不接正式 held / exit / 订单 / 仓位；仅允许历史 runtime JSON 与研究卡追溯，不得恢复旧实现作为当前入口 |
| `R轨` | 已退役归档 | 已从 Phase 5 活跃门槛、RL research 主页面、人工审核待办、cloud review training_post_eval 提示和 offline_eval_compare canonical dispatcher 降级，并已删除 R轨 producer / runner / readout 实现、手动 runner 与专属测试 | 不进入正式训练默认口径；仅允许历史 runtime JSON 与研究卡追溯，不得恢复旧实现作为当前入口 |
| `S轨` | 已退役归档 | 实现文件与专属测试已删除；仅保留 `optional_retired_candidate_tracks=["s_track"]` 和 archive 历史卡用于追溯 | 不再作为 Phase 5 活跃门槛；不得恢复 selector compare/backfill 实现 |
| `Phase 5` | research-only 聚合读板 | 活跃门槛只按 `T轨` 计算，`S/R/D` 只保留可选退役标记 | 保留聚合，不得解释成正式放行 |

### 9.2 共享红线

- `distribution_risk_fact` 当前仍只允许作为 `fix-yj-1` 的 research-only 共享契约。
- `distribution_risk_daily_snapshot` 只负责把 `structure_intent` 同源 `distribution_risk_score` 抽成逐票逐日 SSOT 前置快照。
- `distribution_plan_adjustment` 只允许三档边界：`research_only`、`formal_candidate`、`formal_active`；未显式签出时默认按 `research_only` 理解。
- 在 `T轨` 正式签出前，`distribution_risk_fact` 不得直接改变正式交易计划、订单、仓位、scheduler 主循环、RL observation/reward/action/label/serving、模型 latest/history/manifest。
- 禁止把 `risk_score=NULL` 解释成低风险；禁止把 `research_only` 或 `formal_candidate` adjustment 结果直接写成正式 `default`；`formal_active` 当前也不再新写 `default` alias；禁止四轨绕过共享契约发明第二套同义字段名。

### 9.3 必须保留的入口和产物 marker

- `T轨` formal pre-review：`runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json` 与 history；只允许作为 `trading_plan_brief`、`review_case_pack` 和人工审核中心的只读摘要。
- `T轨` 受控入口：`task_request_inbox -> trader_plan_export request -> TRADER_PLAN_EXPORT handler`；只有显式 metadata 带上 `distribution_t_track_adjustment_enabled=true` 与 `distribution_t_track_usage_boundary=research_only | formal_candidate | formal_active` 时才允许触发。
- `T轨` 自动生产入口：`schedule_job_id=distribution_t_track_pre_open_adjustment`，固定 `09:00 mon-fri`、`plan_generation.mode=read_only`、`distribution_t_track_usage_boundary=formal_active`、`distribution_t_track_formal_active_auto_signoff_approved=true`，且不自动刷新 `trading_plan_brief / daily_signals`；当前只保留 `baseline -> final`，不再新写 `trading_plan_default.json`。
- `R轨` spec/runtime/manual-run/result-readout 实现、手动 runner 与专属测试已删除；历史 runtime JSON 只允许追溯旧实验，不得作为当前训练入口、training_post_eval 提示、serving cutover 或正式 observation adopt 依据。
- `D轨` producer / backfill / formal pre-review 实现与专属测试已删除；历史 runtime JSON 只允许追溯旧解释实验，不得作为当前人工审核待办、正式减仓/退出策略或 held 动作覆盖依据。
- `S轨` 当前仅保留 `optional_retired_candidate_tracks=["s_track"]` 与 archive 历史卡；不得误读成正式 selector 降权、调仓接线或当前 research producer。
- `Phase 5` gate review：`runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json` 与 history；`positive_tracks / ready_for_manual_review_tracks` 只按活跃 `T轨` 门槛计算，`S/R/D` 只作为 retired-candidate 标记，且不得解释成正式放行或人工签出完成。

### 9.4 退役条件

- 单轨退役前必须完成 no-write 复核：生产消费者、测试消费者、文档引用、runtime latest/history 追溯价值、替代读板和回滚方式。
- `S轨` 已完成删除实现阶段；若未来需要重开，必须重新立题、重新证明消费者和业务假设，不得恢复旧实现作为当前入口。
- `R轨` 已完成消费面退役与实现删除；不得直接删除隔离训练历史产物路径，除非未来另做数据保留期治理。
- `D轨` 已完成消费面退役与实现删除；不得直接删除历史产物路径，除非未来另做数据保留期治理。

### 9.5 契约落点

- 共享代码契约：`share/contracts/distribution_risk_contracts.py`
- research-only 上游快照：`zservices/preflight/distribution_risk_daily_snapshot_service.py`
- research-only 事实 producer：`zservices/preflight/distribution_risk_fact_service.py`
- `T轨`：`zservices/preflight/distribution_t_track_plan_adjustment_service.py`
- `S轨`：实现已删除；历史卡归档在 `docs/archive/distribution_risk_s_track_implementation_card_2026_05.md`
- `R轨`：实现、手动 runner 与专属测试已删除；历史卡保留在 `docs/research/distribution_risk_r_track_implementation_card_2026_05.md`
- `D轨`：实现与专属测试已删除；历史卡保留在 `docs/research/distribution_risk_d_track_implementation_card_2026_05.md`
- `Phase 5`：`zservices/preflight/distribution_phase5_gate_review_service.py`
- 版本锚点：`DISTRIBUTION_RISK_FACT_SCHEMA_VERSION`、`DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION`
- 历史细节保留在 `docs/research/distribution_risk_*_track_implementation_card_2026_05.md`、`docs/archive/distribution_risk_s_track_implementation_card_2026_05.md` 与 `docs/archive/fix-yj-1-summary-archive.md`，本文不再重复长篇过程说明。
