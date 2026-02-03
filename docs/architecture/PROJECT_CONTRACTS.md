# 项目级契约与约束索引（Trad）

> 目的：存放项目级高成本约束/契约/SSOT 索引/阶段门禁等内容，供长期维护与反脑裂使用。
>
> 迁移说明：原 DESIGN.md 中的项目特定内容已按用户口径迁出（2026-01-23）。
> 本文件作为项目契约索引的 canonical 入口之一；DESIGN.md 仅保留工作规范。

---

1. TradeGate（门禁）边界（文档约束）

TradeGate 的目标不是“预测”，而是把“是否允许交易/为何允许/证据是什么”变为可回放事实，并可被离线对照验证。

- Gate 的职责（允许）
  - 输出稳定契约的“门禁决策事实”：`trade_enabled/decision/reason/evidence/gate_version_id`；
  - 写入落盘事实（SSOT），供回放、对照、审计与后续进化使用；
  - 默认不改变生产交易行为（例如默认 PASS），直到离线对照（W10）证据充分。
- 进化路径（强约束）
  - 允许按 `gate_version_id` 演进版本：`gate_v0`（facts-only）→ `gate_v1_preview`（输出更强 evidence，但不改变行为）→ `gate_v1_governed_artifacts`（输出治理版并行产物，不破坏默认消费者）→ `gate_v1_enforce`（真正影响交易行为）。
  - 禁止“开关级回滚/开关级回灌”作为方案前提：门禁启用与回滚只能通过
    - `gate_version_id` 的版本推进/回退（代码发布级），以及
    - Git 提交回滚（默认 `git revert`）。
  - 任何会影响交易行为的 `gate_v*_enforce`，必须以“离线对照证据充分”为前置条件；否则视为违反进化边界。
  - 离线对照证据的最小交付物（强约束）：
    - 必须生成可回放的“离线对照报告”并落盘为 SSOT（例如 `runtime_data/trade_gate_offline_compare_last.json`、`runtime_data/trading_plan_offline_eval_last.json` + history）；
    - 报告只用于“人工审核与发布级决策”，禁止自动切换/自动晋升/自动启用 enforce；
    - Web/UI 只能做“提示与跳转 + 记录审核确认（ack）”，不得在 UI 内发明门禁规则或绕过发布级流程。
- 实现边界（强约束）
  - canonical 实现必须位于 `zservices`（或更下层）且遵守分层合约；`scripts/*` 只允许作为 CLI / migration shim。
  - 禁止 `zservices/*` 反向依赖 `scripts/*`（否则会引入不可控的导入面与分层污染）。
- Trader/Planner 的职责（禁止越界）
  - Trader 不得依赖“隐式门禁/口头约定”；必须以落盘事实与契约为唯一依据；
  - Planner 不得在 UI/脚本层发明新门禁规则绕开 Gate 契约。
 - 失效策略（强约束）
  - 禁止静默降级：门禁依赖缺失/导入失败必须被健康检查与测试捕获；
  - 对生产链路的影响必须可被回归验证（单测/集成/容器健康检查至少其一）。

2. 日常闭环的“信号/计划”统一入口（强约束）

目标：把每日工作流的关键产物（signals / trading_plan）收敛到稳定契约与唯一入口，避免调度器
硬依赖某个 `strategies/*` 或 `scripts/*` 的“临时实现文件”而导致闭环不可验证、不可演进。

- 调度器运行形态（强约束）
  - 生产调度器唯一进程：使用独立 `scheduler` 容器常驻运行（`python -m zservices.jobs.data_update_scheduler`）。
  - Web/UI 禁止内嵌启动 `DataUpdateScheduler`；UI 只读展示与触发稳定入口，不得启动第二个调度器进程污染 SSOT。
  - 心跳 SSOT（仅代表进程存活）：`runtime_data/background_services/scheduler.json`。


- Web/UI 触发任务的跨进程请求契约（强约束）
  - 目标：UI 不直接执行“下载/生成计划/离线评估”等任务；UI 只写入请求事实（SSOT inbox），由 `scheduler` 容器消费并创建 canonical `DataUpdateTaskType` 任务，再写入回执事实（SSOT receipts）。
  - 唯一入口（共享卷 SSOT）：
    - 请求 inbox：`runtime_data/task_requests/inbox/*.json`
    - 回执 receipts：`runtime_data/task_requests/receipts/{request_id}.json`
    - 已处理请求归档：`runtime_data/task_requests/processed/{request_id}.json`
    - 失败请求归档：`runtime_data/task_requests/failed/{request_id}.json`
  - request JSON schema（稳定字段；可扩展但不得改语义）：
    - `request_id`（str，建议 uuid hex）
    - `request_type`（str，白名单：`data_download` / `trader_plan_export` / `trading_plan_offline_eval` / `trade_gate_offline_compare`）
    - `source`（str，例如 `ui:data_management` / `ui:trading_plan` / `cli`）
    - `requested_at`（str，UTC ISO8601）
    - `payload`（dict，不同 request_type 的参数体；未知字段允许但必须被 scheduler 忽略或显式拒绝，禁止静默改变生产语义）
    - `payload_hash`（str，sha256；由 `request_type + payload` 的稳定 JSON 计算；用于幂等去重）
  - receipt JSON schema（稳定字段；可扩展但不得改语义）：
    - 透传 `request_id/request_type/source/requested_at/payload/payload_hash`
    - `status`（str：`accepted` / `rejected` / `skipped`）
    - `reasons`（list[str]，仅在 `rejected/skipped` 场景出现）
    - `created_task_ids`（list[str]，accepted 时可能为空：例如“已满足/无需重复创建任务”的幂等优化）
    - `resolved`（dict，scheduler 对 payload 的解析/默认补齐结果；用于可观测性与契约对齐）
    - `processed_at`（str，UTC ISO8601）
    - `processed_at_ts`（float，unix epoch seconds）
  - UI 触发白名单（当前只开放 2 类，强约束）
    - `data_download`：创建 `DataUpdateTaskType.STOCK_PRICE`（支持 `download_mode=initial_download/daily/weekly_redownload`）
    - `trader_plan_export`：创建 `DataUpdateTaskType.TRADER_PLAN_EXPORT`（默认 `plan_generation.mode=generate_if_missing`，避免覆盖 daily_workflow 的当日计划）
  - 运维/CLI 补跑触发（UI 不提供按钮，强约束）
    - `trading_plan_offline_eval`：创建 `DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL`（facts-only，对照/评估证据；默认由 scheduler 周末 cron 生成）
    - `trade_gate_offline_compare`：创建 `DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE`（facts-only，对照/评估证据；默认由 scheduler 周末 cron 生成）



- 信号生成（Signals）
  - canonical：`zservices/trading/signal_generation_service.py`
  - 历史迁移 shim：`strategies/opponent_signal_generator.py`（已清零删除：`8491e7fc9`）
  - 输出契约（最小稳定口径）：CSV/DF 至少包含 `symbol` 与 `position_size`（供治理与下游
    兼容使用），其余字段可扩展但不得破坏既有字段含义。

- 交易计划生成（Trading Plan）
  - canonical：`zservices/trading/trading_plan_generation_service.py`
  - 历史迁移 shim：`scripts/ai/generate_trading_plan_from_trader.py`（已清零删除：`6ee0ae6e1`）
  - 禁止：`zservices/*` 反向依赖 `scripts/*`（若存在，必须迁移为 canonical 入口）
  - 输出契约（最小稳定口径）：在 `output_dir` 内生成 `trading_plan_{trader_type}.json`
    或 `trading_plan_default.json`，并保证 `trading_plan.status` 取值受控（例如 `ok` /
    `no_signals` / `risk_blocked` / `error`）。
    - 证据字段（不改变交易行为，仅用于可回放/可评估）：落盘 JSON 允许包含 `signals`（list），每行至少含 `symbol` 与 `target_position`。
      - 成本口径一致性（Phase C3，强约束）：
        - `plan_metadata.cost_model` 必须记录本次计划生成所使用的成本口径快照（至少包含 `commission` 与 `slippage`）。
        - `runtime_data/trading_plan_offline_eval_last.json` 的回放/评估必须优先复用该 `cost_model`，避免“线上计划 vs 离线评估/回测”口径不一致的脑裂。
        - 若缺失 cost_model：允许回退默认费率，但必须在评估报告中记录 `cost_model_source`（例如 defaults）。
      - 证据字段允许扩展 `diagnostics`（dict）：必须为本地 SSOT 可回放事实；不得触网取数。
        - 推荐包含：`diagnostics.market_env`（MarketEnvJudge 概率输出摘要）与 `diagnostics.data_freshness`（本地 OHLCV 覆盖/最新日期）。
        - 行为变更只允许通过显式 policy 字段驱动（例如 `diagnostics.trading_policy`），并且必须落盘：`version` + 参数快照 + 触发原因；禁止隐式“兜底/猜测”改变 orders。
        - `diagnostics.market_env` 可以作为 TradingPolicy 的输入证据之一；其映射必须 deterministic 且可回放，避免“中性=缺数据”的误解。
        - TradingPolicy 仅允许作用于 default/team plan；各 trader 单独计划（per-trader artifacts）保持 evidence-only（避免重复换手/重复清仓）。
        - `market_env` 的 `cap_factor` 仍保留为 governed artifacts 建议来源；当 TradingPolicy 启用时，风险预算以 `diagnostics.trading_policy` 的落盘参数快照为准（而非隐式推断）。
        - `diagnostics.trading_policy`（schema_version=1，最小稳定口径建议）
          - `status`: success/skipped/error（必须受控；skipped 必须给出 reason）
          - `policy_version`: 例如 `tp_policy_v1`
          - `turnover_definition`: `daily_turnover = trade_value / nav`（买入/卖出分别计入 budgets）
          - `inputs`: market_env 摘要 + 账户快照摘要（cash/total_value/positions_count）+ signals 摘要
          - `budgets`: `target_cash_ratio`, `max_daily_turnover_buy`, `max_daily_turnover_sell`（可选 `max_daily_turnover_total`）
          - `thresholds`: `entry_delta_score`, `take_profit_ladder`（规则版止盈分批卖）
          - `effects`: `turnover_estimated`, `gross_exposure_before/after`, `holdings_changed_symbols` 等 facts-only 汇总
      - 本地行情读取（强约束，D1/D2）
        - 回测/对照/离线评估链路禁止触发隐式下载；必须只读取本地落盘行情 SSOT（`trad_data/unified/raw/...`）。
        - 统一入口：`zinfra.persistence.unified_data_manager.get_local_unified_data_manager()`（不得在上述链路中使用默认 `get_unified_data_manager()`）。
        - 缺数据策略（强约束，先严格后可解释降级）：
          - 系统性缺失（缺文件 / max_date 落后于 as_of/window_end）：必须 fail-fast（显式报错/显式失败），禁止“空数据继续跑”造成假评估。
          - 个体短历史（新上市/历史不足，min_date 晚于所需窗口起点）：允许“可解释剔除”继续跑，但仅限 **<=2 只**；超过阈值必须 fail-fast（避免 Universe 变形导致评估无意义）。
          - 计划生成证据窗口口径（已确认）：`candidate_ohlcv_lookback_days = 180`（日历天回看窗口，映射到本地开市日窗口）。
        - 预检事实 SSOT（monitoring-only，不改变交易行为）：
          - `runtime_data/local_market_data_preflight_last.json`（+ history）记录 window_start/window_end/缺失/落后/短历史剔除清单等 facts，用于审计与复现。
          - `excluded_symbols` 来源允许两类（都会在计划生成阶段合并并用于过滤 snapshot；不回写 plan_inputs）：
            - 上游显式输入：`plan_inputs.candidate_pool.excluded_symbols`（人工/运维剔除清单）。
            - 计划生成内部自动剔除：local-only preflight + tradability（停牌/不可交易）得出的 `auto_exclusions`（facts-only 写入 `diagnostics.candidate_pool_exclusions.auto_exclusions`）。
      - orders vs signals（强约束，避免 SSOT 脑裂）
        - `signals` 是回放/离线评估的 canonical 事实输入（RealDailyBacktestEngine 回放使用 signals）。
        - `trading_plan.orders` 仅作为“可执行性预览/汇总展示”的产物（例如 scheduler 导出汇总、UI 展示），不得被当作回放 SSOT。
        - 可执行性证据（facts-only，便于解释“为何无订单/订单金额偏小/为何资金利用率低”）：计划生成会在 `diagnostics.executable_orders` 写入
          `missing_price_count/missing_price_preview/transaction_cost_rate/cash_before/cash_after/decision_value`
          以及 `buy_order_count/sell_order_count/buy_value_total/sell_value_total/transaction_cost_estimate_total` 等字段（不改变交易行为）。
        - 另外会写入 `diagnostics.executable_orders.summary`（稳定分桶摘要；即使 skipped/error 也应存在）：`reason_code` + 关键比率（例如 `buy_value_ratio_of_decision_value`），用于 UI 快速展示与排障（facts-only）。
      - Production rule (Phase B): CandidatePool is NOT an order list.
      - Monitoring-only: `TRADING_PLAN_OFFLINE_EVAL` may read `runtime_data/trading_plan_offline_eval_last.json` and record a facts-only summary into `runtime_data/evolution_monitor_history.json` (no behavior change).
        Default generator MUST NOT convert candidate symbol lists into equal-weight orders.
        Per-trader plans MUST carry signals evidence derived from local SSOT snapshots when available (to avoid offline eval empty_universe).
        Default generator id is `zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline`.
      - Phase B2 arbitration (contract-first, evidence-driven):
        - Contracts MUST live in `zservices/trading/contracts/*` (stable dataclasses + JSON mapping).
        - `trading_plan_default.json` MUST be the team final plan artifact (primary consumer).
        - Team fusion MUST be deterministic and based on local SSOT only:
          - Candidate/score SSOT: `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
          - optional facts-only field: `universe_exclusions`（选股阶段“停牌/不可交易”过滤摘要；生产快照通常是全局摘要，replay/backfill 可能是按 trader 分桶；仅用于诊断/解释，不得改变交易语义；计划生成会在 `diagnostics.universe_exclusions` 中透传）
          - Weight evidence SSOT: `runtime_data/trading_plan_offline_eval_last.json` (+ history)
        - Weighting rule (minimal, stable):
          - Prefer horizon=60 metrics when available.
          - Use relative performance vs equal_weight baseline as the primary signal for trader weights.
          - Missing/invalid evaluation evidence MUST NOT silently trigger “candidate => equal-weight orders”; fallback is deterministic neutral trader weights + diagnostics (scores invalid => `no_signals`).
          - Staleness gate（强约束，facts-only safeguard）：若 `runtime_data/trading_plan_offline_eval_last.json.window_end`
            距离当前 `as_of_date` 超过 **10 个交易日**，必须忽略该权重证据（`arbitration_weights.reason=offline_eval_stale`），避免“过期评估”静默污染当日计划。
        - Long-only constraint (A股规则): generated signals MUST NOT contain negative `target_position`.
    - 离线评估证据（强约束，A+B 基线）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
    - governed artifacts（版本演进规则，强约束）
      - `gate_v1_governed_artifacts` 阶段允许“默认消费者”发布级切换到 governed 口径，但不得通过运行时开关切换（必须代码发布级 + 可回滚）。
      - 输出文件口径（无歧义，供默认消费者使用）：
      - 默认消费的计划文件（行为口径）：`trading_plan_{trader_type}.json`
      - baseline 备份文件（证据口径）：`trading_plan_baseline_{trader_type}.json`
      - governed 标记：`plan_metadata.governed=true` 且 `plan_metadata.generator_id` 标识为 `tp_v1_governed`。
    - 一致性约束（你已确认）：当同一工作流存在 `cap_factor` 治理建议时，默认消费者对全部 trader 采用一致的治理口径（缺失 per-trader governance 时回退到 default）。

2.1 账户资金 SSOT（PaperTrading 模拟盘，强约束）

目标：让“次日计划的金额/仓位”与“纸面交易回放的资金/持仓”统一使用同一套可回放 SSOT，避免 UI 默认值（例如 100000）造成误判。

- 事实来源（SSOT）
  - PaperTrading 回放报告（由调度器生成，facts-only，本地数据）：`runtime_data/paper_trading_last.json`（+ history）
  - PaperTrading 自反馈摘要（供治理链路消费，facts-only，小型 SSOT）：`runtime_data/paper_trading_feedback_last.json`
    - 门禁配置（paper-only；缺失是否阻断、覆盖/天数阈值）：`config/system/paper_feedback_gate_config.json`
      - `enforce_missing_feedback`: true 时“缺失即暂停晋升/进化”（仅 paper-only；不影响建议生成主链路）
  - 账户快照（供计划链路消费，facts-only）：`runtime_data/accounting/account_snapshot_last.json`（+ history）
  - 账户事件（仅用于“出入金”）：`runtime_data/accounting/account_events.jsonl`
  - 初始化/重置标记（清零持仓、重置初始资金）：`runtime_data/accounting/account_epoch.json`

- 时间对齐（防穿越，强约束）
  - 回放执行：T+1 open 成交；估值：当日 close（见 `RealDailyBacktestEngine`）
  - 计划生成（as_of_date=D）使用的资金/持仓快照：以 D 日收盘后的模拟盘状态为准（不会偷看 D+1 数据）

- 重置/出入金语义（强约束）
  - 重置（epoch）：以 `account_epoch.reset_at` 为新起点，忽略该日期之前的回放历史与出入金事件；持仓清零；现金=initial_capital
  - 出入金事件：仅允许 `deposit/withdraw`（不允许通过 UI 手填仓位/总资产）；事件按日期生效并被回放/快照纳入

- 调度器行为（强约束）
  - `TRADER_PLAN_EXPORT` 在生成计划前必须确保 `account_config` 可用（默认优先使用 PaperTrading 派生快照）；缺失时 fail-fast，禁止静默回退为默认资金值。


2.2 仲裁权重 SSOT（离线评估驱动 + carry-forward，强约束）

目标：在“团队最终计划（default/team plan）”的信号融合中，使用**可回放的证据**驱动权重，
同时避免因离线评估缺失/过旧导致的“每天权重口径漂移或回退为等权”。

- 事实来源（SSOT）
  - 离线评估证据（输入）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - 仲裁权重（输出，供计划生成读取）：`runtime_data/trading_plan_arbitration_weights_last.json`（+ history）
    - history：`runtime_data/trading_plan_arbitration_weights_history/*.json`

- 使用规则（强约束，赚钱语义优先）
  - 若离线评估证据满足新鲜度门槛（默认：`<= 10` 交易日滞后）且质量门槛满足：从离线评估计算权重并写入 weights SSOT；
    - 质量门槛：evidence_quality / data_quality / plan_coverage；
    - 允许最多 `<= 1` 个 trader 质量不足不阻断更新（默认常见是 `explorer`），超过则视为质量不足。
  - 若离线评估缺失/过旧/质量不足：允许沿用上一期已生效权重（carry-forward），但必须满足“最大沿用期限”（默认：`<= 30` 交易日滞后）；
  - 若超过最大沿用期限或 staleness 无法判定：必须回退为等权，并在 diagnostics 中显式标记 `equal_weight_due_to_expired_weights` 或 `weights_staleness_unknown`（禁止静默）。


- 平滑与限幅（强约束，降低换手与成本）
  - EMA 平滑：`w = 0.2 * w_new + 0.8 * w_prev`（默认 alpha=0.2）
  - 单次更新限幅：每个 trader 权重变化绝对值 `<= 0.1`（默认 max_delta=0.1）
  - 平滑/限幅后必须归一化（sum=1.0），保证 deterministic。

- 影响范围（边界）
  - 仅影响“team plan 信号融合（arbitration_weights）”，不改变各 trader 自身计划的生成逻辑；
  - 任何权重生效/沿用/回退都必须写入计划 diagnostics（可读、可回放、可审计）。



3. 选股（CandidatePool）数据覆盖与降级规则（强约束）

目标：确保选股链路不会因“本地 SSOT 字段缺失”而产空，且禁止造假数据。

- MoE 选股排序策略（职责边界，强约束）
  - `MoECoordinator` 只负责“单标的决策融合”（门控+专家→动作/置信度/收益/风险），不提供选股 API（避免脑裂）。
  - “从候选股票里选 TopK”的排序策略属于 `StockSelector`（选股层）的职责：
    - 配置入口：`config/config.json -> stock_selector.moe_selection_score_strategy`（可被 runtime registry 覆盖）
    - 允许值：`weighted_average`（默认）/ `max_confidence` / `majority_vote`
    - 约束：策略仅影响“排序分数/TopK”，不得引入任何假数据字段；缺失数据必须丢弃/降级并在 diagnostics/facts-only 中显式暴露。

- 约束（必须）
  - StockSelector 的基本面筛选不得硬依赖“财报成长/健康”等字段，除非该口径已落盘为本地 SSOT 并可离线读取。
  - 当未注入 tushare_loader 且本地仅有 daily_basic 日频快照（trad_data/unified/raw/stock/fundamental/daily/*_fundamental.csv）时：
    - 允许启用 daily_basic-only 评分/评级（基于 pe/pb/ps/dv_ttm/市值 等子集）；
    - 允许复用本地行情 date snapshot 派生特征（avg_amount_60d/return_20d/volatility_20d/close_latest）；
    - 禁止生成随机/假字段作为兜底；
    - 必须在 diagnostics 中显式标记 fundamental_data_mode（例如 daily_basic/comprehensive）。
  - 概念边界（必须，避免脑裂）：
    - `StockPoolManager` = Universe 垃圾股过滤（字段少、可本地稳定覆盖），其结果与诊断以 `runtime_data/stock_pool_last.json` 为准；
    - `StockSelector` = 在 Universe 内做候选评分/排序（可更丰富，但必须遵守本节的 SSOT 覆盖/降级规则）。

4. 交易日历(TradingCalendar) SSOT(强约束)

目标: 避免"交易日历窗口回退/多真值源"导致评估与计划链路脑裂。

- 唯一 SSOT: trad_data/unified/trading_calendar.csv
- 允许的 cache: trad_data/unified/calendar_cache/* (例如 trading_calendar.db)
  - cache 允许删除/重建; 不得被任何业务逻辑当作真值读取(真值永远以 CSV 为准)。
  - 若 cache 存在但为空/过期/与 CSV 不一致, 只能作为性能优化线索, 不得影响窗口切片结果。
- 覆盖要求: SSOT 必须覆盖"过去窗口 + 未来窗口(例如未来 2 个月)"; 覆盖不足时:
  - 非离线模式: 允许调用 tushare.trade_cal 补齐并覆盖写回 CSV (source=tushare.trade_cal)。
  - 离线模式: 必须 fail-fast 或返回空并由上游显式处理(不得静默回退为"工作日推断")。

5. 架构契约（Import Linter）

分层与训练域边界以 Import Linter 合约为准（配置位置：`pyproject.toml` 的 `[tool.importlinter]`）。

- 必须维持的核心契约（示例）
  - `Layered Architecture`：`zui -> zservices -> zcore -> zinfra` 的依赖方向不得反向；
  - `Training Layer Boundaries`：`strategies.ai_traders` 不得依赖 `zinfra/zcore/zservices/config/trad_data/news/zui`（训练域必须通过契约/类型层协作）。
- 失效策略（强约束）
  - 禁止静默降级：`lint-imports` 返回非 0 必须被健康检查或测试捕获（fail-fast）。


6. 配置治理（运行时 SSOT，强约束）

目标：把环境差异相关的关键配置（Mongo/Redis/路径）收敛为“单一事实源”，避免硬编码散落与静默回退。

- 允许的事实源（SSOT）
  - Mongo：`zinfra.config.mongo_settings`
  - Redis：`zinfra.config.redis_settings`
  - 路径（data_dir 等）：`zinfra.config.path_settings`
- 默认策略（强约束）
  - 默认行为必须保持不变（未提供 env 时按既定默认值运行）。
  - 仅当 env 显式提供且为空串时 fail-fast（禁止“空串当未设置”的静默降级）。
  - 生产链路如依赖缺失/导入失败必须被健康检查或测试捕获（fail-fast）。
 - 治理检测（强约束）
    - 必须检测 SSOT 漂移：除上述 SSOT 模块外，不得直接读取这些关键 env（`os.getenv` / `os.environ.get`）。
    - 必须有最小金丝雀：对“SSOT fail-fast”与关键指标计算做无外部依赖自检，捕获“算错但不崩/静默降级”。

7. 测试数据隔离（强约束）

- 测试/工具链路不得污染生产数据目录：当检测到测试环境（pytest/unittest/测试入口脚本）时，数据根必须写入 `test_unified/*`（例如 `/app/trad_data/test_unified/raw/...`），禁止写入 `/app/trad_data/unified/*`。
- 目的：避免“跑测/调试脚本”在宿主机挂载目录下生成或复活错误的 `trad_data/unified/unified/*` 目录结构。


8. 组合根（Composition Root）与跨层装配（强约束）

目标：在不破坏 Import Linter 分层合约的前提下，允许“跨层依赖”的唯一合法位置，用于
DI 注册/服务装配，避免把装配逻辑散落在 zinfra/zcore/zservices 等层内导致反向依赖。

- 唯一允许位置
  - 仓库根部组合根模块：`bootstrap_app_services.py`

- 允许做的事（必须保持薄）
  - 仅做“注册/装配/委托”：
    - 向 `zinfra.di.Container` 注册实现（例如 `zoned_evolution_runner` 等）；
    - 向 `share.di.get_global_registry()` 注册服务（例如 `technical_indicators_service`）。
  - 允许 import `zservices` / `zcore` / `zinfra`，但只允许用于装配。

- 禁止做的事（硬约束）
  - 禁止在组合根里新增业务规则/策略逻辑/静默吞错；
  - 禁止在各层内部（尤其 zinfra）通过动态导入/字符串导入绕过 Import Linter，形成
    “门禁通过但代码仍可跨层”的暗门。

- 验收（必须）
  - `docker compose exec app sh -lc "cd /app && lint-imports --config pyproject.toml --debug"`


9. 文件规模治理口径（强约束）

目标：用简单且有效的方式控制超大文件带来的长期维护成本。

- 口径
  - 超大文件：文件行数 > 800 行（必须纳入治理计划）

- 治理策略（最小集合）
  - 每批次只治理 TOP5（按行数降序）；
  - 仅允许同层内拆分（不跨层迁移），保持对外行为与契约不变；
  - 任何拆分必须附带最小回归验证（至少跑一次 lint-imports + 关键路径 pytest 子集）。


10. 选股官（监督学习 / MoE）边界（强约束）

目标：让选股官逐步具备“可交易语义一致、可复现、可评估、可演进”的真实能力；同时严禁任何
“模拟/假数据/硬编码兜底”混入训练、评估与生产选股决策。

- 分层职责（强约束）
  - Layer-1（CandidateGeneration）：只负责 universe 尊重 + 低成本过滤/粗排序 + 按 trader_type
    分流；不得引入学习/模型推理。
  - Layer-2（StockSelection）：负责最终排序/选股决策；监督学习（SL）优先落在此层；MoE 仅作为
    Layer-2 的可选实现细节（允许 shadow/灰度）。

- 数据真实性红线（强约束）
  - 禁止：随机收益率/模拟基本面/默认值伪造特征（例如“缺数据就填 PE=15”）进入训练样本或生产选股。
  - 允许：`tests/` 中使用合成数据验证机制（不落盘、不进入训练/生产、不被 UI 展示）。
  - 缺数据策略：要么丢弃样本并计数，要么 fail-fast（明确错误），禁止静默降级为“看起来像真的”。

- 训练/落盘入口（强约束）
  - 选股训练相关的“定时训练入口”必须位于 `zservices/training/*`，并写入可回放事实（history/manifest）。
  - 调度器只允许调用 canonical 入口；不得从 UI/脚本层发明训练规则绕开契约。

11. TeamDecisionCoordinator (Phase B3, contract-first, strong constraint)

12. Evolution monitor (UI-only, non-blocking)

Goal: provide replayable evolution monitoring facts for Web/UI without impacting the trading-plan production chain.

- canonical service: `zservices/governance/evolution_monitor_service.py` (`EvolutionMonitorService`)
- DI key: `evolution_monitor` (via `service_locator.try_get("evolution_monitor")`)
- SSOT: `runtime_data/evolution_monitor_history.json` (facts-only JSON snapshot)
- UI: `zui/pages/evolution_monitoring_page.py` reads SSOT only (empty state on missing data; no demo data)

目标: 把 "trader -> arbitration/fusion -> risk/position -> gate -> persist" 固化为唯一的 canonical 生产入口, 并与 SSOT/evidence 绑定, 避免 UI/脚本/调度器各自拼装交易语义导致脑裂。

- canonical 入口(强约束)
  - `zservices/trading/trading_plan_generation_service.py` 是唯一 production 计划生成入口(默认消费者: `trading_plan_default.json`)。
  - Phase B3 的 team 中枢实现放在 `zservices/trading/team_decision_coordinator.py`(或同层模块), 由上述 canonical 入口调用。
  - UI 只能做: 触发 canonical 入口 + 展示落盘事实; 禁止 UI 直接调用 `strategies/*` 生成 signals/plan。
  - Current implementation: `zservices/trading/trading_plan_generation_service.py::TeamDecisionCoordinator` (planned extraction later).

- 输入契约(最小稳定口径)
  - candidate SSOT: `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - weight evidence SSOT: `runtime_data/trading_plan_offline_eval_last.json`(+ history)
  - trader signals: 必须来自本地行情/本地特征(OHLCV 等)；允许以候选池/选股分数做“候选预筛”，但禁止把候选列表直接等权变订单
  - market env: `zservices/market_env/market_env_judge_service.py` 输出(缺失允许空态, 但必须写入 diagnostics, 不得造假数据兜底)
  - portfolio/account snapshot: 本地 SSOT(缺失时允许以 deterministic default 生成 evidence-only artifacts, 但不得静默扩大下单语义)

- 输出契约(最小稳定口径)
  - `trading_plan_default.json`: team final plan, `orders` 必须小且可回放, `signals` 仅作为 evidence 字段
  - `trading_plan_{trader}.json`: per-trader artifacts/evidence
  - diagnostics: 必须包含 arbitration weights/evidence reason, 以及 gate facts(参见 TradeGate 章节)

- 硬约束(业务+安全)
  - A-share long-only: `target_position >= 0` 且不得产生做空语义
  - CandidatePool is NOT an order list: 禁止把候选 symbol 列表静默等权变订单
  - Default/team plan rebalance (execution semantics): may emit sell-to-zero orders for holdings not in the new target; buy sizing may use simulated sell proceeds. Per-trader artifacts keep this disabled to avoid duplicated liquidation.
  - 影响交易行为的 gate enforce 必须先有离线对照证据(参见 TradeGate 进化路径); Phase B3 默认仍以 facts/preview 为主

- B3-2 实施约束(强约束, 防脑裂)
  - 本地数据优先: TeamDecisionCoordinator 生成 signals 时应优先尝试读取本地 OHLCV(通过 UnifiedDataManager 等本地数据层)
  - 可观测降级: 若本地行情缺失/无法加载, 允许回退到 B1(选股分数派生)以保持闭环可跑, 但必须在 `diagnostics` 明确记录 `fallback_mode` 与缺失原因, 禁止静默切换
  - 规模治理: 每个 trader 的最终可执行订单上限由配置约束(默认 0-3)；候选评估上限(例如 top-N 候选)仅用于控制本地读取成本, 不等价于“订单数量”

  - 双层仲裁语义(长期最优, 但必须渐进)
    - Layer-1(宏观/中观): 基于 market env + 历史离线评估证据推导 risk budget / trader weights
    - Layer-2(微观): 基于 portfolio/执行可达性做冲突解决与订单生成(复用 Planner/SignalConverter/PositionSizer)
      - 说明: 允许复用历史 DoubleLayerArbitrator 的“分层仲裁思想”（legacy 代码已删除），但任何复用必须先对齐输入/输出契约并受测试保护。

13. 训练/优化/回测验证（Phase C, 强约束）

目标：补齐系统“自进化能力”的可落地闭环，但必须遵守：本地 SSOT、可回放证据、发布级晋升、
不污染生产交易语义。

- 分层边界（强约束）
  - 训练/优化/回测是“证据链路 + 产物链路”，默认不直接影响生产交易行为。
  - 任何会影响生产交易行为的变更，只允许通过 `preview -> governed_artifacts -> enforce`
    三阶段推进，并要求离线对照证据充分 + 人工 ack；禁止 UI/运行时开关自动晋升/回滚。
    - 例外（paper lane）：允许基于周末证据任务自动落地到 `runtime_data/paper_active/`（可审计/可回滚，且不改写 git 跟踪配置）。

- 数据真实性与随机性政策（强约束）
  - 禁止：在训练/评估/回测中生成“合成行情/合成基本面/随机收益率”作为事实输入（`tests/` 里的合成
    数据仅限机制验证，不得落盘/不得被 UI 展示/不得进入训练样本与生产链路）。
  - 允许：训练算法内部使用随机性（采样/探索/初始化），但必须满足“可复现”：
    - seed/超参/数据窗口/特征版本/代码版本（git hash）必须写入训练 run 的 manifest（SSOT）。
    - 任何随机性不得渗透到生产计划生成链路（production plan 必须确定性，除非显式以 SSOT 记录的 governed 产物输入）。

- 训练与评估 SSOT（强约束）
  - 训练历史：`runtime_data/training_history.json`（事实汇总）+ 可选 history。
  - 训练 run 产物目录：`runtime_data/training_runs/<run_id>/`（manifest/metrics/artifacts 指针）。
  - 离线评估报告：`runtime_data/trading_plan_offline_eval_last.json`（+ history）。
  - Raw snapshot 覆盖审计：`runtime_data/raw_snapshot_coverage_last.json`（facts-only；用于识别关键 raw 数据缺口，并作为 paper-only 晋升/自动进化的硬门禁输入之一）。
  - TradingPolicy 调参报告：runtime_data/trading_policy_tuning_last.json（+ history，facts-only：综合评分网格扫描；不自动修改生产参数）。
  - paper 自动进化（周频，paper-only）
    - paper-active TradingPolicy：`runtime_data/paper_active/trading_policy_config.json`
    - 回执/闸门/原因：`runtime_data/paper_active/paper_auto_evolution_last.json`（+ history）
  - 晋升证据：`runtime_data/promotion_evidence_last.json`（+ history），并记录人工 ack（例如 `runtime_data/promotion_ack_history.jsonl`）。
  - 人工审核 ack（facts-only；强流程门禁输入）
    - SSOT：`runtime_data/manual_review_ack.json`
    - append-only 审计：`runtime_data/manual_review_ack_history.jsonl`（全量）；`runtime_data/promotion_ack_history.jsonl`（promotion 兼容）
    - 约束：ack 只记录“人已审核/已知悉”，不得触发任何自动切换/自动晋升/自动 enforce。
    - item_id 契约（稳定）：`promotion_evidence:{report_id}` / `promotion_evidence:autogen_preview:{report_id}` / `paper_auto_evolution:{window_end}`
    - paper lane 例子：`paper_auto_evolution:{window_end}` 必须 ack 后才允许写入 `runtime_data/paper_active/trading_policy_config.json`；
      AutoGen paper 晋升必须 ack `promotion_evidence:autogen_preview:{report_id}` 后才允许写入 `runtime_data/paper_active/trader_model_overrides.json`。
  - 约束：任何 governed/enforce 的启用，必须能指向上述 SSOT 并可回放验证。

  - Trader RL 训练闭环（Phase C1，契约优先）
    - canonical 入口：`zservices/training/rl_training_runtime.py`
      - 只允许读取本地 SSOT（最小：本地 OHLCV + 交易日历）；禁止触网取数。
      - 必须以“两级火箭”的思想落地二级火箭：先 broad（多股票泛化训练）→ 再 fine（按 trader 候选池/风格适配微调）。
      - 必须落盘可回放事实：run manifest/history + 模型产物指针 + 评估摘要（多 horizon 指标）。
    - 调度入口（migration shim，保持导入面）：（已清零删除）
      - 原 shim：`zservices/ai/rl_training_scheduler.py`（已清零删除：`03621023e`）
      - 说明：如未来确需恢复旧导入面，只允许“纯委托/别名/最小包装”；不得在 shim 内新增业务规则/吞错。
    - 计划来源（唯一）：`config/training_schedule.json`
      - 训练计划必须明确频率（weekly/daily）与 day_of_week；禁止在代码中硬编码 Trader 集合。
      - 训练元数据（seed/采样上限/阶段 timesteps 等）允许通过 task.metadata 透传并写入 manifest（用于可复现）。

- MarketEnv → 风险预算/仓位（强约束）
  - facts-only：必须写入 `trading_plan*.json` 的 `diagnostics.market_env`（本地指数 SSOT 推导，缺失则显式 `skipped/unknown`）。
  - consumer baseline（允许的确定性行为）：default/team plan 允许使用 MarketEnv 作为 TradingPolicy 输入之一，产生“现金比例/换手预算/入场阈值”等**显式**风险预算，并写入 `diagnostics.trading_policy` 参数快照（可回放、可审计）。
    - 注意：这不是 runtime 开关；属于发布级（代码+git）行为变更，且必须可用离线对照/回测复现其收益与成本。
  - governed_artifacts：可并行输出 `trading_plan_governed_*.json`，将 MarketEnv 建议转换为 `governance.cap_factor/position_size`（证据明细必须落盘）。
  - enforce：仅在离线对照证据充分且人工 ack 后，才允许发布级切换默认消费者到 governed 口径（例如自动替换 baseline 的 policy 参数来源）。

14. TradingPolicy StopLoss + AutoGen Champions（Phase C2，强约束）

14.1 TradingPolicy（赚钱语义基线）— StopLoss 契约

目标：把“止损/减仓”从零散规则/孤岛代码，收敛为 default/team plan 的确定性基线，并把证据写入计划 diagnostics，便于回放/离线对照/调参。

- 唯一 SSOT（配置，git 跟踪）
  - `config/system/trading_policy_config.json`
- 消费入口（生产语义）
  - `zservices/trading/trading_policy_service.py::apply_trading_policy`
  - 计划生成默认仅对 `default/team plan` 生效（避免影响 per-trader evidence 口径）。

- StopLoss 口径（必须统一）
  - 基准价：`cost_price`（持仓加权平均成本价，来自 `account_snapshot_last.json` / plan generation account_config）
  - 触发依据：`loss_pct = (current_price - cost_price) / cost_price`
  - “趋势延续概率”在生产链路 **不允许返回模拟值**：只能使用本地 OHLCV 的确定性特征（例如 lookback 均线/斜率/回撤），并把计算证据落盘到 diagnostics。

- TradingPolicy.stop_loss_policy JSON schema（稳定字段；允许扩展但不得改语义）
  - `stop_loss_policy.enabled: bool`
  - `stop_loss_policy.baseline_price: "cost_price"`（固定枚举）
  - `stop_loss_policy.lookback_days: int`
  - `stop_loss_policy.min_bars: int`（历史不足时降级：只用 loss_pct；必须写 diagnostics）
  - `stop_loss_policy.severity_ladders: list[{"name": str, "loss_pct": float, "sell_fraction": float}]`
  - `stop_loss_policy.thresholds_by_context: dict`
    - key 维度（两层）：`{plan_context}/{market_env}`
    - `plan_context`：`team`（当前生产只消费 team；预留 future：`trend/stable/opportunistic/explorer`）
    - `market_env`：必须使用 `MarketEnvironment.value`（见 `share/types/market_environment_types.py`）

- 输出契约（计划 diagnostics，facts-only）
  - `diagnostics.trading_policy.stop_loss`
    - `status: success|skipped|partial`
    - `baseline_price: cost_price`
    - `applied_symbols: list[str]`
    - `per_symbol: {symbol: {loss_pct, severity, sell_fraction, trend_evidence, reason}}`
    - `data_warnings: list[str]`

14.2 AutoGen（一级火箭：冠军策略）SSOT 契约

目标：让“策略群生成/评估/冠军策略”具备可回放事实链，且 **不允许返回任何模拟/兜底结果**，避免业务误导。

- 唯一 SSOT（产物）
  - `runtime_data/autogen_champions_last.json`（最新一次冠军策略快照）
  - `runtime_data/autogen_champions_history/*.json`（history）
- 生成入口（调度器任务）
  - `DataUpdateTaskType.AUTOGEN_CHAMPION_REFRESH`（weekly 或按需触发）

- `autogen_champions_last.json` schema（稳定字段）
  - `status: success|failed`
  - `generated_at: str`（UTC ISO8601）
  - `run_id: str`
  - `start_date/end_date: str`（回测窗口）
  - `champions_by_trader_type: {trader_type: {strategy_id, parameters_summary, overall_fitness, metrics_summary}}`
  - `universe_by_trader_type: {trader_type: list[str]}`（冠军评估使用的候选集快照；facts-only）
  - `artifacts: {path_or_ref: ...}`（例如候选集、评估报告、失败原因）
  - `is_stub: false`（强约束）

- 评估语义（强约束）
  - AutoGen 回测必须接入 `backtest/engine/real_daily_backtest.py`（T+1 open，强防 lookahead）。
  - 若数据缺失/回测无法执行：必须 fail-fast，champions SSOT 记为 `failed` 并写明 `reason`；禁止返回空洞“看起来像真的”指标。

- 影子消费（Shadow Consumption，强约束：不影响生产交易语义）
  - 目标：让 AutoGen champions **先产出 preview trading plan**，并在周末离线评估里对照 current plan，形成“可回放晋升证据”，而不是直接替换生产策略。
  - Preview Plan SSOT（按日落盘，facts-only）
    - 路径：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_autogen_preview_{trader_type}.json`
    - 语义：只包含 signals（目标仓位），不作为 production 执行输入；缺失时视为 `skipped`（不得伪造）。
  - Offline Eval SSOT（周末对照报告扩展）
    - `runtime_data/trading_plan_offline_eval_last.json` 的 `results[*]` 增加 `candidate_autogen_preview`（结构与 `candidate`/`candidate_governed` 一致）
    - 若 preview 覆盖不足：`candidate_autogen_preview.metrics.success=false` 且 `reason=autogen_preview_missing_or_insufficient_coverage`
  - 晋升证据（只读建议，不做自动切换）
    - `runtime_data/promotion_evidence_last.json` 增加 `autogen_preview_recommendation`（facts-only），用于 UI 人工审核中心提示

  - Paper lane 自动晋升（可选；不影响生产语义）
    - 语义：只在 paper lane 生效（runtime_data/paper_active），用于“更自动化”的模拟盘演进；不改写 git 跟踪配置，也不触发生产 enforce。
    - 配置开关：`config/system/paper_autogen_promotion_config.json`
    - 生效 SSOT：`runtime_data/paper_active/trader_model_overrides.json`（trader 信号源覆盖：source=autogen_champion）
    - 回执/审计：`runtime_data/paper_active/paper_autogen_promotion_last.json`（+ history）
