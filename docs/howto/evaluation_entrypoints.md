# docs/howto/evaluation_entrypoints.md
#
# 文件路径：docs/howto/evaluation_entrypoints.md
# 文件名：evaluation_entrypoints.md
# 文件职责：评估/回测/治理“入口索引（SSOT）”，用于防止新人或其他 AI 再造一套评估体系（脑裂）。
#
# 约束：
# - 这里只记录“稳定入口 + 产物路径 + 口径边界”，不引入新概念/新框架。
# - 任何新增评估产物，必须在这里加一条索引（或复用现有条目），否则视为脑裂风险。

## 0. 评估口径总约束（先看）

- **执行口径 SSOT**：T+1 开盘执行，参考 `backtest/engine/real_daily_backtest.py`
- **统一评估契约 SSOT**：`share/contracts/evaluation_contracts.py`
- **统一评估器（训练域）**：`strategies/ai_traders/unified_training_evaluator.py`
- **统一评估 P1 设计稿**：`docs/howto/unified_evaluation_p1_design.md`
- **禁止静默降级**：缺依赖/缺数据必须显式失败或输出 facts-only diagnostics（见 `docs/architecture/PROJECT_CONTRACTS.md`）

## 0.2 现状 → 目标（避免把“统一评估器”误解为又一套评估体系）

- 现状（Current）
  - `share/contracts/evaluation_contracts.py`：**唯一 I/O 契约**（EvaluationRequest/Result/Response）
  - `strategies/ai_traders/unified_training_evaluator.py`：**统一评估路由器（Router）** + 少量历史兼容（legacy_ssot_adapter）
    - 重要说明（facts-only）：legacy_ssot_adapter 仅用于兼容旧调用 `evaluate(performance_dict, EvaluationConfig)`，
      只读取输入 dict 里的 `fitness/overall_fitness` 作为 overall_fitness；未提供则为 0.0（避免隐藏评分规则导致脑裂）
  - `backtest/engine/backtest_engine.py` / `backtest/engine/real_daily_backtest.py`：真实回测执行口径（T+1 open）
  - AutoGen 专用评估器链路：已退出当前正式入口；如历史文档仍提到 `zservices/autogen/evaluator.py`，应视为旧链留痕；当前正式边界以 `README.md + docs/architecture/PROJECT_CONTRACTS.md` 为准
  - `zcore/evaluation/ssot_evaluator.py`：因果/反馈分析（与“回测执行”不同职责；不要混用为 backtest）
- 目标（Target）
  - **对外只有一个评估入口语义**：调用方只面向 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` + 契约字段
  - **内部可多实现，但不允许多口径**：Backtest/SSOT/增强评估都必须回填到同一份 EvaluationResult 指标结构
  - **SSOT evaluator 不允许“默认假装可用”**：未注入就 fail-fast（当前实现已满足）

- 常见混淆（必须避免）
  - `share/contracts/unified_evaluator_schema.py::EvaluationConfig` **不是**对外业务契约（历史/示例 schema），不要在业务/证据模块中使用。
  - 业务/证据模块的唯一配置契约：`share/contracts/evaluation_contracts.py::EvaluationConfig`（含 commission/slippage/metadata 等，且与 UnifiedTrainingEvaluator 对齐）。

## 0.3 常见误区（脑裂高发点）

- 误区 1：以为 `UnifiedTrainingEvaluator` 会自动把所有历史兼容路由都“自己初始化好”
  - 事实：当前正式入口只要求 SSOT / Backtest / 增强评估口径可用；历史 AutoGen 路由已退出，不应再被当成现行能力
- 误区 2：把 `zcore.evaluation.SSOTEvaluator` 当作回测引擎
  - 事实：它是“反馈/因果分析”组件；执行口径以 `RealDailyBacktestEngine` 为准

## 0.4 DoD（可执行验收条款）：Backtest vs UnifiedEvaluator 不矛盾

- DoD-Convergence-1（核心一致性）：同一份 `EvaluationRequest`（同 market_data/同成本/同策略）下：
  - direct engine：`RealDailyBacktestEngine.run_backtest(request)` 的 `daily_returns/trade_history` 为事实源
  - unified 路由：`UnifiedTrainingEvaluator.evaluate(request, model_or_engine=engine)`
  - 要求：unified 的 `PerformanceMetrics.total_return/volatility/sharpe_ratio/total_trades` 必须可从 engine facts 推导且与期望一致（禁止“success=True 但指标全 0”）
  - 回归测试：`tests/backtest/test_unified_backtest_metrics_convergence.py`

- DoD-Convergence-2（证据字段稳定性）：Unified(backtest) 必须携带可回放的最小 facts（用于证据报告/门禁审计）：
  - 路径：`EvaluationResponse.result.metadata.engine_facts`
  - 必含字段（key 必须存在；值可为空列表，但禁止缺 key）：
    - `start_date: str`
    - `end_date: str`
    - `universe: list[str]`
    - `daily_returns: list`（可为空；但若 engine 产出则必须透传）
    - `order_history: list`（可为空；但若 engine 产出则必须透传）
  - 回归测试：`tests/backtest/test_unified_backtest_engine_facts_contract.py`

## 0.5 白名单（迁移期）：允许 direct backtest 的模块（必须显式登记，防止入口扩散）

- 原则（强约束）
  - **允许 direct backtest 的目的**只能是“生成 SSOT 评估证据产物”（reports/runtime_data），而不是在业务流程里偷偷走另一套口径。
  - 除以下白名单外，新增任何 `RealDailyBacktestEngine/BacktestEngine` 的 direct 调用，视为脑裂风险：必须改走 `UnifiedTrainingEvaluator.evaluate(EvaluationRequest)` 或先更新本文档再实施。

- 白名单列表（当前代码事实）
  - （当前为空）本项目已完成主流程收敛：业务/证据侧不再允许 direct backtest import。
  - 测试代码（回归语义）：`tests/backtest/*`、`tests/e2e/test_unified_evaluation_pipeline.py`

- 迁移方向（Target，先 A 后 B）
  - Phase A（已做）：先确保 unified(backtest) 指标可从 engine facts 推导（DoD-Convergence-1）。
  - Phase B（后做）：逐步把白名单中的 direct backtest 调用，统一收敛到 `UnifiedTrainingEvaluator(BACKTEST)` 作为对外入口；engine 仅作为执行事实实现。

- 已迁移（不再属于 direct backtest 白名单）
  - Autogen 评估器/冠军刷新/门禁校准：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `BacktestEngine`）。
  - TradeGate 离线对照报告：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。
  - TradingPlan 离线评估/纸面交易/策略调参报告：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。
  - 选股周对比（deep backtest 证据）：已统一通过 `UnifiedTrainingEvaluator(BACKTEST)` 路由回测（不再 direct import `RealDailyBacktestEngine`）。

## 1. 选股：SL vs LGBM 周度对比（冻结分支的证据来源）

- 稳定入口（复用，不再造）：
  - 服务：`zservices/trading/stock_selection_moe_weekly_compare_service.py`
  - 工具脚本：`tools/run_stock_selection_weekly_compare_p0.py`
- 产物（SSOT）：
  - last：`runtime_data/stock_selection_moe_weekly_compare_last.json`
  - history：`runtime_data/stock_selection_moe_weekly_compare_history/*.json`
- 口径边界：
  - 只比较 SL vs LGBM；MoE 必须 `excluded_from_comparison`
  - deep backtest 只是“评估证据”，不直接进入生产推荐（见 `MY/fix-xuangu-2-archived-20260217.md`）

## 2. 交易计划：离线评估（Offline Eval）与治理报告

- 稳定入口：
  - 离线评估：`zservices/trading/trading_plan_offline_evaluation_service.py`
  - 周治理聚合：`tools/diagnostics/weekly_governance_review.py`
  - Walk-forward 摘要：`tools/diagnostics/walk_forward_governance_report.py`
- 产物（示例；以服务内常量/README 为准）：
  - `runtime_data/governance/walk_forward_governance_report_last.json`（+ history）
  - `runtime_data/trading_plan_offline_eval_last.json`（+ history）
- 口径边界：
  - “off vs shadow/apply”的对照应从 SSOT 报告读取，而不是手工截图/口头结论
  - team gate 的 diagnostics：`trading_plan_default.json.diagnostics.team_gate`（见 `docs/howto/team_gate_replay.md`）
  - 正式赚钱结论只认：`offline_eval` 的 `total_return / sharpe_ratio / max_drawdown / volatility / trade_count / win_rate / profit_factor`，再配合 `execution_diagnostics.cost.turnover` 读代价；缺值允许透传为 `None`，禁止在证据/UI 层自己再算一份。
  - 自 `2026-03-21` 起，若统一评估主链已提供 `profitability_after_fee / turnover_cost_ratio / avg_monthly_return_20d / profitable_month_ratio_20d`，允许把它们作为“更贴真钱的人话补充指标”；但它们仍是对 `offline_eval + promotion_evidence + phase25` 的补强，不替代正式放行结论。
  - 自 `2026-03-21` 起，训练后统一读板还会补充 P1 facts-only 结论：
    - `baseline_delta`（相对业务基线 / incumbent 的差值）
    - `multi_window_consistency`（多窗口稳定性）
    - `cross_seed_consistency`（跨 seed 稳定性）
  - 当前首个落点：
    - `tools/run_rl_high_budget_training.py` 产出的 `traders.<trader>.evaluation_p1`
    - `tools/show_rl_training_batch_summary.py` 的 `evalp1.<trader>` 行
  - 历史 UI 指标工具 `advanced_metrics_calculator` / `model_specific_metrics_calculator` 已删除；如果未来要补新指标，必须从 `PerformanceMetrics` 契约一路透传到 `offline_eval`，不能绕主链。
  - Phase 0（组合持仓落地）新增 diagnostics（facts-only；用于“是否生效/为何降级/为何分批”的可读证据）：
    - `trading_plan_default.json.diagnostics.position_sizing`（仓位上限层：cap；默认 enforce 生效；如需先观测可设为 shadow）
    - `trading_plan_default.json.diagnostics.rebalance_scheduler`（分批执行器：今日推进多少；默认 enforce 生效；如需先观测可设为 shadow）
    - `trading_plan_default.json.diagnostics.degradation_events`（降级事件汇总，人话：哪些能力没生效/为何；禁止悄悄降级）
    - 离线对照（facts-only；不改生产配置）：`tools/submit_phase0_offline_compare_request.py`（经 scheduler canonical task 生成）
      - 你要看的“数字化原因”：`reason` / `reason_metrics.window_start|window_end|window_trading_days` + `metrics.delta.*`
      - 你要看的“模块是否真的触发”：`artifacts.phase0_effects_on_window_end_plan.position_sizing|rebalance_scheduler`
  - Phase 1（卖出/减仓证据，先诊断版；不直接影响订单）：
    - `trading_plan_default.json.diagnostics.exit_policy`（人话：把“建议卖/不卖”的数字化证据先落盘；真正影响交易前必须先做离线对照验证）
    - 离线对照（facts-only；不改生产配置）：`tools/submit_exit_policy_offline_compare_request.py`（经 scheduler canonical task 生成）
      - 你要看的“数字化原因”：`reason` / `reason_metrics.window_start|window_end|window_trading_days` + `metrics.delta.*`
      - 你要看的“实际是否动过仓位”：`artifacts.exit_policy_effects_on_window_end_plan.exit_policy_flags_on_plan`
      - 批量跑（提速 + 可复跑/可续跑；不会改变生产语义）：
        - 入口：`--window-ends-file runtime_data/window_ends_position_sizing_last12.txt --resume --continue-on-error`
        - 注意：`--window-ends` 支持空格分隔多个日期，例如：`--window-ends 2026-03-02 2026-02-23`
        - 汇总 SSOT：`runtime_data/exit_policy_offline_compare_batch_last.json`（+ `runtime_data/exit_policy_offline_compare_batch_history/*.json`）
  - Phase 1.5（仓位模式 A/B 对照，SSOT；用于决定 `kelly_cap_only` vs `bayes_kelly`）：
    - canonical service：`zservices/trading/position_sizing_mode_offline_compare_service.py`
    - 正式提交入口：`tools/submit_position_sizing_mode_offline_compare_request.py`
    - 人话：统一生成“bayes_kelly 到底有没有更赚钱、会不会更不稳”的数字化证据，不再直接跑旧诊断脚本。
    - 汇总 SSOT：`runtime_data/position_sizing_mode_offline_compare_batch_last.json`（+ history）
    - 你要看的“数字化原因”：`reason_metrics.delta_total_return / delta_max_drawdown / delta_trade_count`
    - 你要看的“是否真的生效”：`artifacts.phase0_effects_on_window_end_plan.position_sizing` 与 `mode_effective / apply_mode_effective / status / reason`
  - Phase 0.5（校准层，SSOT；用于后续自动切换/退出策略的数字化证据）：
    - 服务：`zservices/trading/score_return_calibration_service.py`（facts-only；默认随周末 offline-eval 一起生成）
    - 工具脚本：`tools/calibrate_score_return_once.py`
    - 一行摘要：`docker compose exec -T scheduler sh -lc "python tools/show_score_return_calibration.py"`
    - 产物：`runtime_data/score_return_calibration_last.json`（+ history）
    - 判定是否可用于 governed/enforce（生产发布级）：看 `diagnostics.ready_for_governed_enforce`（fail-closed；且要求 evidence_mode==real_weekly）
    - 判定是否可用于 paper/dev 对照：看 `diagnostics.ready_for_paper_enforce`（样本/过期足够即可；不要求 real_weekly）

## 3. AutoGen：已退出当前正式入口

- 当前口径：
  - AutoGen champions / warm-start / 门禁校准 / 进度读板 已从当前正式主链删除。
  - 若本地仍有历史运行期文件，应按 `docs/architecture/PROJECT_CONTRACTS.md` 的删除标准清理，不再作为系统能力说明。

## 4. RL 训练：产物/门禁/加载（训练地基）

- 稳定入口：
  - scheduler：`DataUpdateScheduler → scheduler_training_mixin_rl_training._execute_rl_training_task()`
  - runtime：`zservices/training/rl_training_runtime.py`
- 产物：
  - 模型：由 `ModelArtifactStore` 落盘（SSOT）
  - 正式冠军：`runtime_data/trader_rl_incumbent_registry.json`
  - 训练历史：`runtime_data/training_history.json`（审计追溯；非加载 SSOT）
- 口径边界：
  - 必须带 `quality_gate` 元数据；不通过也要留痕（训练记录不能丢）
  - 当前正式冠军选择口径：优先读 `trader_rl_incumbent_registry.json`，缺失时才允许从历史 artifact 兜底挑兼容冠军；不再按“最新模型”理解正式加载口径
  - 当前常规正式训练模式：`scratch / self_bootstrap_continue`
  - 当前正式训练安排：`config/training_schedule.json` 允许按 trader 写 `formal_repeat_runs / smoke_repeat_runs / repeat_seed_stride`
    - runner 入口：`tools/run_rl_training_from_schedule.py`
    - scheduler 入口：`scheduler_training_mixin_rl_training._execute_rl_training_task()`
    - 两者必须共用同一 repeat 语义；若只改其中一侧，视为训练口径脑裂
    - 截至 `2026-03-22`，常规 formal repeats 也会优先续当前 batch 内 best-so-far challenger，并补 `repeat_search_reuse_diagnostics`（人话：直接提醒有没有机械重复搜索）
    - 截至 `2026-03-23`，repeat 还允许显式区分 `formal_repeat_selection_mode / smoke_repeat_selection_mode`
      - `new_pool`：每轮独立采样候选池，更像泛化验证
      - `same_pool`：复用上一轮 `selection_symbols.json`，更像续训机制诊断
      - 读板要同时看：`repeat_results[].repeat_selection_mode` 与 `repeat_summary.best_repeat_* / latest_repeat_*`
      - 当前正式纪律：这两种只保留为诊断工具；默认正式周训 / 高预算长训不要求 `same_pool + new_pool` 双跑，常规主线仍按单一正式训练口径执行
    - 截至 `2026-03-23`，若 `--schedule-path` 指向 `runtime_data/tmp/` 下的临时/诊断 schedule，`tools/run_rl_training_from_schedule.py` 必须显式加 `--allow-diagnostic-schedule`
      - 人话：防止把 `same_pool/new_pool` 诊断配置误当成正式周训练入口，导致夜跑口径脑裂
  - 当前正式优化身份证：`optimization_context / optimization_lane / optimization_pack_id / compare_baseline_run_id`
  - 当前正式同池对照身份证：`selection_reuse_run_id / selection_reuse_required / selection_reuse_summary_line`
    - 人话：以后看正式训练结果，不只知道“这轮是续训还是冷启动”，还要知道“这轮到底属于哪组优化实验、拿谁做对照、是否与 control 复用了同一批候选股票”
  - `shadow_reset_candidate` 只做观察 challenger，不直接覆盖 incumbent registry，且自 `2026-03-24` 起仅允许通过显式诊断工具触发
  - `stable / trend / opportunistic / explorer` 当前正式默认：只要存在兼容 incumbent，就优先按历史冠军继续训练；若要做 `shadow_reset_candidate`，必须显式使用 `tools/run_rl_shadow_reset_diagnostic.py`
  - MoE expert 加载只用于 shadow 诊断（选股 recommendation 不接 MoE）
  - 运行 howto：`docs/howto/rl_self_bootstrap_shadow_reset.md`

## 5. 如何运行（容器标准命令）

- 单测（示例，按需挑关键链路）：
  - `docker compose exec -T app sh -lc "python -m pytest -q tests/unit/zservices/jobs/test_daily_workflow_stock_price_gap_repair_hook.py"`
  - `docker compose exec -T app sh -lc "python -m pytest -q tests/unit/zservices/test_trading_plan_team_gate_policy_modes.py"`
