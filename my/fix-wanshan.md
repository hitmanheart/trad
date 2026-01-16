# fix-wanshan.md

- 结论小结（先给结论）
  - 本文档是‘下一阶段（以炒股赚钱为目标）’的工作总入口与交接 SSOT；新开窗口后：先读 `DESIGN.md`（最高约束）→ 再读本文档（可落地计划）→ 如需追溯再读 `my/fix-liucheng.md`。
  - 下一阶段的核心方法：证据驱动（可回放 SSOT）→ 离线对照/回测 → 发布级晋升；禁止 UI/运行时开关自动切换或 enforce。
  - 现有系统已具备‘本地数据→计划落盘→离线评估→晋升证据→Web 只读展示’的骨架；下一步重点是把‘赚钱’定义成稳定口径，并建立可重复的离线评估/回测/晋升节奏。

- 本次收尾状态（as-of 2026-01-13）
  - 已落地（代码+git，可回放）
    - 周度证据按 unique `window_end` 计数（防止重跑刷周数）；同一 `window_end` 默认跳过（支持 force_rerun 调试但不计入证据）。
    - profitability_gate / execution_sanity / trader_evidence 完整性：均以 SSOT 派生为准，Web 只读展示 + ack 仅记录。
    - 周度证据进度（facts-only SSOT + Web 展示）：实现已合入；是否落盘取决于调度器是否运行到派生步骤。
    - Web-only 纪律：移除“生成/刷新报告”类 UI 写入口（避免隐形主线）。
  - 仍待完成（不是“缺代码”，而是缺证据/运行）
    - 周度证据数量不足：离线评估 history 的 unique `window_end` 仅 2 个；距离建议门槛 `min_weeks=4` 还差 2 周。
    - `runtime_data/weekly_evidence_progress_last.json` 尚未出现：需要调度器跑到对应派生步骤（或手工触发一次派生以验证链路）。

- 工作背景（as-of 2026-01-13）
  - my/fix-liucheng.md：上一窗口完成的‘主链路收敛 + 证据闭环 + 纪律固化’归档文档。
  - 当前项目定位：A 股 long-only；只生成次日交易计划，不自动下单；目标是通过可回放证据不断提高胜率与收益风险比。

- 最高约束（必须遵守，避免脑裂/误回归）
  - 约束来源优先级：DESIGN.md > 本文档 > 其他 MD/代码。
  - 任何会影响交易行为的变化，必须走：facts → preview → governed_artifacts → enforce。
  - enforce 只能发布级（代码+git）推进与回滚；Web/UI 的 ack 只能记录‘已阅’，不得触发运行时自动切换或自动晋升。
  - 禁止触网取数作为训练/评估/回测事实输入；训练允许随机性但必须可复现（seed/窗口/代码版本落盘）。

- 当前系统事实（关键入口 / SSOT 路径 / 责任边界）
  - daily_workflow（时间串联器，不发明交易语义）
    - 配置：config/daily_workflow_config.json
    - 任务链（示例）：数据采集→股票池→基本面→（对手盘∥选股）→计划导出→信号导出
  - 交易计划生成（canonical 入口）
    - 入口：zservices/trading/trading_plan_generation_service.py
    - 触发者：zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py
    - 关键约束：CandidatePool != orders；A 股 long-only；orders 必须小（默认 0-3）
  - 离线评估/回测（赚钱口径的证据链核心）
    - TradingPlan 离线评估：zservices/trading/trading_plan_offline_evaluation_service.py
      - 产物 SSOT：
        - runtime_data/trading_plan_offline_eval_last.json（+ history 目录）
      - 评估引擎：backtest/engine/real_daily_backtest.py:RealDailyBacktestEngine（T+1 open 执行语义，强防 lookahead）
      - 统一成本口径：优先从 plan_metadata.cost_model 读取（commission/slippage）
    - TradeGate 离线对照：zservices/trading/trade_gate_offline_compare_service.py
      - 指标口径（当前实现）：total_return / sharpe_ratio / volatility / max_drawdown / trade_count
      - 产物 SSOT：
        - runtime_data/trade_gate_offline_compare_last.json（+ history）
  - 晋升证据（facts-only）
    - 生成：zservices/trading/promotion_evidence_service.py（读取 TradingPlan 离线评估 SSOT）
    - 产物 SSOT：
      - runtime_data/promotion_evidence_last.json（+ history）
    - Web 审核确认：
      - runtime_data/manual_review_ack.json（KV 快照）
      - runtime_data/promotion_ack_history.jsonl（append-only）
  - 预检与反脑裂（facts-only）
    - 本地数据覆盖率预检：
      - runtime_data/local_data_coverage_last.json（+ history）
    - 隐形主线扫描：
      - runtime_data/invisible_mainline_scan_last.json（+ history）

- Anti-Split（反脑裂）调研（证明复用现有能力，不另起炉灶）
  - 检索关键词（<=10）
    - TradingPlanGenerationService / TRADER_PLAN_EXPORT / TeamDecisionCoordinator / TradeGateService / TRADING_PLAN_OFFLINE_EVAL
    - trading_plan_offline_eval_last.json / promotion_evidence_last.json / RealDailyBacktestEngine
    - StockPoolManager / StockSelector
  - 关键命中摘要（<=10）
    - zservices/trading/trading_plan_generation_service.py：计划生成 canonical 入口（含 cost_model 快照落盘）
    - zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py：把选股快照路径写入 plan_inputs 并触发计划生成
    - zservices/jobs/data_update_scheduler/scheduler_training_mixin.py：周度离线评估任务与晋升证据派生
    - zservices/trading/trading_plan_offline_evaluation_service.py：用 RealDailyBacktestEngine 回放计划 signals 并生成 A/B 基线
    - zservices/trading/promotion_evidence_service.py：从离线评估 SSOT 生成晋升/切换建议（facts-only）
    - zservices/trading/trade_gate_service.py：门禁事实输出（默认 facts-only）
    - zservices/trading/trade_gate_offline_compare_service.py：门禁对照证据（不改变行为）
    - backtest/engine/real_daily_backtest.py：唯一真实回测执行语义（T+1 open）
    - trad_data/stock_pool_manager.py + zservices/jobs/data_update_scheduler/scheduler_stock_selection.py：Universe/选股入口

- 下一阶段目标（赚钱导向的可落地定义）
  - 目标不是预测，而是提升长期有效性：通过可回放证据把策略改进变成可验证的工程迭代。
  - 最小赚钱指标（必须可回放、口径稳定、可对照）
    - 主指标：total_return（总收益）
    - 风险：max_drawdown（最大回撤）与 volatility（波动）
    - 风险调整：sharpe_ratio
    - 交易行为：trade_count（用于识别过度交易与空跑）
  - 必须包含的基线（避免自嗨）
    - A：cash（全程空仓）
    - B：equal_weight（同 universe 等权）
    - C：index（可选，非强依赖；用于人类 sanity check）

- 旧 README 可借鉴的设计思想/能力（以“融入当前主线”为准；避免脑裂重复造轮子）
  - SSOT（单一事实源）
    - 已融入：`runtime_data/*`（评估/门禁/晋升/人工 ack）、`reports/trader_plans/*`（计划落盘）、`trad_data/unified/*`（统一数据与交易日历）。
    - 约束：路径与关键 env 的真值源以 `zinfra/config/path_settings.py` 为准（避免绕过 SSOT 直接读 env/硬编码）。
  - 分层与单入口（Layering + Single Entry）
    - 已融入：Import Linter 合约（`pyproject.toml`）+ canonical trading 入口（`zservices/trading/*`）+ 组合根（`bootstrap_app_services.py`）。
    - 约束：任何“新规则/新模块/新默认行为”必须先写入 `DESIGN.md`，否则视为禁止。
  - DAG 调度（每日/周度闭环）
    - 已融入：唯一调度器 `zservices/jobs/data_update_scheduler/scheduler.py` + 各 mixin（selection/plan_export/training）。
    - 策略：赚钱闭环只绑定“可回放产物链路”（计划落盘→离线评估→晋升证据→人工确认），避免把新闻/政策/训练变成硬依赖入口。
  - 治理与可观测性（facts-only → governed artifacts）
    - 已融入：`trading_plan_governed_*.json` 并行产物、`runtime_data/promotion_evidence_last.json`、`runtime_data/manual_review_ack.json`。
  - 执行抽象（Execution Abstraction）
    - 已存在能力：`zcore/execution/i_execution.py` 与 `zcore/execution/paper_trading.py`（PaperTradingVenue）。
    - 当前主线语义：离线评估以 `backtest/engine/real_daily_backtest.py` 为唯一执行语义；是否进一步统一到 PaperTradingVenue 属于跨层演进，必须先更新 `DESIGN.md` 再实施。


## 下一步实施方案（长期最优；分阶段落地）

- 结论小结（先给结论）
  - 本方案以“统一执行语义（撮合/费用/滑点/交易规则）+ 可回放 SSOT + 周度离线对照证据”为主线，目标是减少回测-线上口径脑裂，提高“赚钱改进”可验证性。
  - 执行引擎的长期最优方向：把 `PaperTradingVenue` 明确为执行语义的唯一撮合内核，并通过测试把 A 股关键规则固化；`RealDailyBacktestEngine` 作为日频回放编排器，继续坚持 T+1 open 强防 lookahead。
  - 任何会改变交易行为的升级仍必须走发布级晋升（代码+git），UI/运行时不得自动 enforce。

- D0（契约/口径固化 + 调研闭环；先把“怎么验证赚钱”说清楚）
  - D0-1：执行语义与 SSOT 对齐（以代码事实写清楚）
    - 调研结论：`backtest/engine/real_daily_backtest.py` 已使用 `zcore/execution/paper_trading.py:PaperTradingVenue` 进行撮合，并通过 prev_close 执行涨跌停校验；规则包括一手(买入100股倍数)、T+1 卖出限制、涨跌停价检查。
    - 文档动作：在本文固化“唯一执行语义=RealDailyBacktestEngine(T+1 open)+PaperTradingVenue(撮合规则)”与关键配置来源（commission/slippage 来自 plan_metadata.cost_model）。
    - 验收：任何新窗口仅凭本文即可准确定位执行语义与口径来源，不再出现“旧路径/旧引擎”指引。
  - D0-2：把“赚钱”的验收门槛写成可执行规则（防止只在单周/单窗口自嗨）
    - 建议：连续 N 周（建议 N>=4），至少 2 个 horizon（建议 20/60）上，净成本后 candidate 不显著劣于 equal_weight；否则暂停扩展改动先排查数据/成本/执行语义。
    - 参数解释（与代码/证据一致）：
      - 口径补充：min_weeks 实际按“unique window_end”计数；同一 window_end 的重复重跑会被去重（避免误把重跑当成多周证据）。
      - min_weeks：最近多少个周度离线评估历史报告作为窗口（越大越稳健，越小越敏感）。
      - horizons：对照的评估窗口长度（交易日数；例如 20/60），避免只在短窗有效。
      - epsilon_ret：容忍带；允许 candidate 相对 equal_weight 的轻微劣化仍视为可接受（用于对抗噪声/成本估计误差）。
    - 实现：晋升证据派生时计算 profitability_gate（facts-only），并在 gate FAIL 时把 recommendation 降级为 propose_pause_and_investigate（仅建议，不自动切换）。
    - 字段位置：`runtime_data/promotion_evidence_last.json` 的 `profitability_gate` + `recommendation.profitability_gate_status`。
    - 触发：先生成离线评估（`runtime_data/trading_plan_offline_eval_last.json` + history），再由调度器周度证据任务派生 promotion evidence（Web 只读展示 + ack）。
    - 纪律：同一 window_end 默认跳过；调试可设 force_rerun=true（重跑不计入周度证据）。
    - 验收：门槛以离线评估 SSOT 报告字段为准（通过 gate 派生汇总，可回放、可复核）；测试：`pytest -q tests/unit/zservices/test_promotion_evidence_service.py`。
  - D0-3：废弃脚本/迁移 shim 审查（避免生产链路暗依赖脚本）
    - 调研范围：`scripts/*`、`zservices/*` 中标注 migration shim/legacy 的模块（例如历史 `scripts/ai/generate_trading_plan_from_trader.py`、`zservices/*` shim）。
    - 输出：列出“仍被生产链路引用”的 shim 清单、替代 canonical、移除窗口、验证命令。
    - 验收：生产链路只依赖 canonical 入口（`zservices/trading/*`、scheduler），脚本只作为 CLI/shim 且可被逐步移除。

    - 产物 SSOT（facts-only）：runtime_data/legacy_shim_audit_last.json（+ history）。
    - 生成位置：由调度器 TRADING_PLAN_OFFLINE_EVAL 任务在生成离线评估后派生（不阻塞生产链路）。
    - Web 展示：系统总览页展示 scripts_import/shim_import 计数摘要。

  - D0-4：本地数据覆盖率/缺失率预检（facts-only，防止“回测结果来自数据缺口”）
    - 目标：在每次周度离线评估窗口上，预检本地 `stock_daily` 覆盖情况（文件存在/关键列存在/日期范围覆盖）。
    - 产物 SSOT：`runtime_data/local_data_coverage_last.json`（+ history）。
    - 生成位置：由调度器 `TRADING_PLAN_OFFLINE_EVAL` 任务在生成离线评估后派生（不触发任何下载）。
    - Web 展示：系统总览页显示覆盖率摘要，用于判断“收益波动是否可能是数据缺失导致”。
    - 验收：覆盖率 ok=False 时，默认暂停扩大策略改动，先修复数据口径/覆盖。

    - 已调研命中（as-of 2026-01-12）
      - 允许的迁移 shim（文档/兼容面；生产主链路不得依赖 scripts）
          - scripts/ai/generate_trading_plan_from_trader.py：历史 migration shim（已清零删除）；canonical 为 `zservices/trading/trading_plan_generation_service.py`。
      - 生产链路/运行代码中的 shim 引用（as-of 2026-01-12）
        - 结论：`scripts_import_findings=0` 且 `shim_import_findings=0`（以 `runtime_data/legacy_shim_audit_last.json` 为准）。
        - 已移除的 shim 引用点（防止回归）：
          - zservices/jobs/data_update_scheduler/scheduler_training_mixin.py：已改为直接调用 `zservices/training/rl_training_runtime.py`（不再依赖 `zservices/ai/rl_training_scheduler.py`）。
          - zservices/jobs/data_update_scheduler/scheduler_core_mixin.py：已改为直接读取 `config/training_schedule.json`（不再依赖 `zservices/training/training_schedule_status_service.py`）。
          - zservices/autogen/run_autogen.py：已改为直接引用 `backtest.engine.backtest_engine.BacktestEngine`（不再依赖 shim import surface）。
        - strategies/capital/canary_manager.py、news/ab_testing/news_policy_ab_tester.py 等：已改为直接引用 zcore.rules.governance.canary_policy（去除 shim，避免契约漂移）。
      - 测试/patch surface 相关 shim（已清理/迁移；避免僵尸 shim）
        - 已删除：`tests/core/test_data_service_coordinator.py`（纯 mock 测试，不覆盖生产语义）。
        - 已删除：`zservices/data_service_coordinator.py`、`zservices/data_service.py`、`zservices/cache_service.py`、`zservices/validation_service.py`（仅供上述测试 patch surface）。
        - 已迁移：`tests/zservices/services/test_gap_analysis_service.py` 改为引用 `zservices/trading/calendar_service.py`；并删除 `zservices/calendar_service.py` shim。
        - 仍保留：`tests/unit/zservices/test_random_utils_shim.py`（约束 `zservices/utils/random_utils.py` 只能作为 shim 重导出）。
      - 当前未发现仓库内引用点（优先直接移除；避免“僵尸 shim”无限期存在）
        - zservices/validation/validation/validation_service_factory.py：已移除（旧路径薄委托）。验证：容器内 grep -R "zservices/validation/validation/validation_service_factory.py" -n . + 运行“质量闸门（全绿）”。

- D0-5：周度证据积累进度（facts-only，Web 可读）
  - 目标：显式展示“离 min_weeks 还差多少周”，避免误以为重跑同一 window_end 就能积累证据。
  - 产物 SSOT：`runtime_data/weekly_evidence_progress_last.json`（+ history）。
  - 生成位置：由调度器 `TRADING_PLAN_OFFLINE_EVAL` 在生成/跳过离线评估后派生（不阻塞生产链路）。
  - Web 展示：系统总览页展示 unique_window_ends / weeks_remaining / min_weeks_target。

- D1（把执行语义固化为“可测试的真实规则”，减少假收益）
  - D1-1：为 `PaperTradingVenue` 补齐关键规则单测（把规则变成不可回归的契约）
    - 必测：一手规则（买入100股倍数）、T+1 卖出限制、涨跌停价校验（依赖 prev_close）、费用/滑点模型分支（Constant vs Realistic/VolumeBased）。
    - 验收：新增单测覆盖上述规则，能在 CI/容器内 fail-fast。
  - D1-2：为离线评估“成本口径一致性”补齐回归测试
    - 目标：确保 `trading_plan_generation_service.py` 写入的 `plan_metadata.cost_model` 被 `trading_plan_offline_evaluation_service.py` 优先复用（并在报告中记录 `cost_model_source`）。
    - 验收：测试断言 report 中 cost_model_source 为 `plan_metadata.cost_model`（或明确的 mixed/defaults）。
  - D1-3：把“执行配置快照”写入离线评估 SSOT（facts-only）
    - 目标：报告记录本次回放所用执行内核与关键参数（例如 engine_id、venue fee/slippage 配置），便于长期对照。
    - 字段位置：`runtime_data/trading_plan_offline_eval_last.json` 的 `config.execution_snapshot`（facts-only）。
    - 验收：SSOT 报告包含可回放的 execution_snapshot，不改变交易行为。

- D2（策略增强只进 governed artifacts；并行评估，用证据驱动晋升）
  - D2-1：把风险/仓位治理建议固定为 governed artifacts 并强制并行评估
    - 目标：任何 cap_factor/仓位治理建议只写入 `trading_plan_governed_*.json`，默认消费者仍读 default。
    - 验收：离线评估同窗输出 candidate_default vs candidate_governed 对照，并可回放。
  - D2-2：把“可执行性约束”纳入评估摘要（facts-only）
    - 目标：在离线评估报告中记录“可执行性观测字段”（facts-only），避免收益来自不可执行行为（先观测不 enforce）。
    - 字段位置：`results.*.candidate.execution_diagnostics`（trade_count/idle_days/signals_last_day.top3_weight_sum 等）。
    - 增补字段（已落地，facts-only）：
      - orders.rejected / orders.rejection_reasons（成交失败原因统计）
      - orders.cash_constrained_partial_fill（资金不足导致的部分成交）
      - cost.turnover / cost.fees_total / cost.slippage_cost_abs（成本/换手证据）
    - 验收：新增字段为诊断/证据，不改变默认交易行为。
    - 晋升证据使用方式（已落地，facts-only）：
      - promotion_evidence 会基于上述 execution_diagnostics 派生 execution_sanity（人类可读摘要）。
      - 当 execution_sanity=FAIL 时，recommendation 会被保守降级为 propose_pause_and_investigate（仅建议，不自动切换）。
      - 字段位置：runtime_data/promotion_evidence_last.json 的 execution_sanity + recommendation.execution_sanity_status。
      - promotion_evidence 也会派生 execution_sanity_calibration（基于已有离线评估 history 的分布摘要，用于校准阈值是否过严/过松）。
      - 对 rejection_reasons 会做粗分类（cash/t_plus_1/lot_size/price_limit/position/invalid_order/other），但原始 reason 仍保留为 SSOT。

  - D2-3：Trader 输出契约硬化（证据更全，避免“隐形主线”）
    - 目标：每个 Trader 的输出除 signals 外，必须同步输出 facts-only 的 `trader_evidence`（输入快照路径/版本/关键理由码/候选池统计/过滤原因统计）。
    - 约束：证据只允许引用 SSOT 路径，不允许在 Trader 内部“兜底下载/触网取数”。
    - 实现：trading_plan_*.json 增加 trader_evidence（facts-only）；离线评估把 window_end 的 evidence 摘要写入 inputs.trader_evidence_*；晋升证据在 evidence 缺失时把 recommendation 降级为 propose_pause_and_investigate。
    - 验收：离线评估 SSOT 与晋升证据 SSOT 能显示每个 Trader 的 evidence 摘要；缺失 evidence 的 Trader 不允许进入晋升评估（仅影响“晋升建议”，不改变交易行为）。
  - D2-4：隐形主线扫描（反脑裂）
    - 目标：对 `scripts/*`、`news/*`、`strategies/*`、`zservices/*` 中任何“绕开 scheduler→trading_plan_generation_service 的路径”做显式扫描与隔离；禁止出现第二条“隐形选股/决策主线”。
    - 方式：新增只读扫描报告（facts-only）列出可疑入口/引用链；先告警再清理。
    - 产物 SSOT：runtime_data/invisible_mainline_scan_last.json（+ history）。
    - 生成位置：由调度器 TRADING_PLAN_OFFLINE_EVAL 任务在生成离线评估后派生（不阻塞生产链路）。
    - 验收：扫描报告为 ok（或可疑入口均为已登记 shim/替代路径），且 import-linter 分层不被绕过。

- D3（发布级晋升/enforce + 清理；避免长期技术债）
  - D3-1：晋升门槛与发布级切换 Runbook
    - 输入：promotion_evidence + 人工 ack（仅记录）
    - 输出：发布级决定是否把默认消费者 prefer governed（而非 UI 开关）。
    - 机制落实：TRADER_PLAN_EXPORT 默认 `prefer_governed_output=False`，仅当任务 metadata 显式指定为 True 才会把 governed 产物写成 canonical（避免隐式切换）。
      - 代码位置：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`（默认行为）+ `zservices/jobs/data_update_scheduler/scheduler_core_mixin.py`（daily_workflow 默认）。
    - 验收：每次切换可复盘（workflow_id/窗口/指标/阈值/审核人），回滚默认 `git revert`。
  - D3-2：清理与去债（在证据与引用闭环后再动手）
    - 动作：对 D0-3 输出的 shim/legacy 清单逐个去引用、加测试、再删除/标记废弃。
    - 验收：删除后仍能通过闸门；导入失败/依赖缺失能被测试捕获（禁止静默降级）。

- 停止条件（出现即暂停扩大改动）
  - 连续多周 candidate 明显劣于 equal_weight 且原因无法解释：先排查数据/成本口径/执行语义是否脑裂。
  - 发现无输入却造单、随机兜底、触网取数迹象：立即回滚。

  - 最小可执行 Runbook（容器内命令；新 AI 按此复现现状）
    - 启动（要求先启动 app）
      - `docker compose up -d app`
    - 质量闸门（全绿）
      - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_pyc_syntax_gate.py"`
      - `docker compose exec -T app sh -lc "cd /app && python tools/checks/no_scripts_imports_gate.py"`
      - `docker compose exec -T app sh -lc "cd /app && ruff check --select E,F,B,I,UP ."`
      - `docker compose exec -T app sh -lc "cd /app && mypy --strict ."`
  - 证据链路（Web-only；SSOT 自动落盘，UI 只读展示 + ack）
    - 默认方式：由调度器按周度/治理任务生成 `runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/trade_gate_offline_compare_last.json`、`runtime_data/promotion_evidence_last.json`。
    - Web 查看：打开人工审核中心/系统总览页，查看 promotion evidence / profitability_gate / trader_evidence 完整性 / 预检摘要。
    - 说明：已移除“生成/刷新晋升证据”按钮，避免 UI 写入造成隐形主线；证据默认由周度任务派生生成。
