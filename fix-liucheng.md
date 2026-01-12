# fix-liucheng.md

- 结论小结（先给结论）：
  - 交易日历唯一 SSOT：`trad_data/unified/trading_calendar.csv`（窗口切片/回放/评估的唯一真值源）。
  - `trad_data/unified/calendar_cache/trading_calendar.db`：非 SSOT 的缓存/遗留物；允许删除/重建；不得作为真值读取（避免“看起来很新但窗口回退”的脑裂）。
  - daily_workflow/DataUpdateScheduler 只做时间计划串联；交易语义必须来自 canonical team pipeline（trader→融合/仲裁→风控/仓位→落盘），禁止把候选池等权变订单。

- 实施状态（as-of 2026-01-11）：
  - ✅ 已落地：per-trader 计划会携带选股快照路径，并可从快照派生 `signals` evidence，避免 offline eval `empty_universe`。
  - ✅ 已落地：`TRADING_PLAN_OFFLINE_EVAL` 读取 `runtime_data/trading_plan_offline_eval_last.json`（SSOT）并把事实摘要写入 `runtime_data/evolution_monitor_history.json`（不依赖 Web/DI 注册；不改变交易行为）。
  - ✅ 已落地：TradingPlan 离线评估会在可用时同时回放 `trading_plan_governed_*.json`（并行产物），生成 `candidate_governed` 指标用于 cap_factor/仓位治理证据对照（不改变交易行为）。
  - ✅ 已落地：晋升证据 SSOT：`runtime_data/promotion_evidence_last.json`（+history）由 `TRADING_PLAN_OFFLINE_EVAL` 自动派生生成；并进入 Web 人工审核中心（仅 ack，不触发自动切换/晋升）。
  - ✅ 已落地：交易日历更新改为 weekly（补未来窗口），并覆盖写入 `trad_data/unified/trading_calendar.csv`。
  - ✅ 已落地：调度默认 key 改为 weekly_trading_calendar_update（兼容 monthly_trading_calendar_update）。
  - ✅ 已落地：交易计划落盘增加 contract_validation（facts-only）+ 回归测试。
  - ✅ 已落地：删除重复实现 zcore/algorithms/position_sizing（收敛到 zcore/position_sizing）。
  - ✅ 已落地：删除重复实现 zcore/algorithms/execution（收敛到 zcore/execution）。
  - ✅ 已落地：移除 stock_price_update 的 cron 兼容分支（只保留 daily_workflow）。
  - ✅ 已落地：ExplorerTrader 生产化（纯本地 OHLCV + 确定性），不再依赖随机/模拟/RL 训练占位；已进入 team pipeline，可产出 0-3 单信号/订单。
  - ✅ 已落地：计划生成会基于 `account_config`（如 Web 持仓输入）构建 portfolio 口径；并为订单附加 `executable`（按 100 股一手取整的可执行数量注释，facts-only，不改变交易行为）。
  - ✅ 已落地：资金口径优先级：`account_config`（Web 输入/未来本地持仓 SSOT） > `TradingPlanGenerationConfig.total_value_default`（无输入时 deterministic default，仅用于 empty state）。
  - ✅ 已落地：清除隐含“100000 基准现金”缩放：`TradingContext.size_positions` 不再做基准缩放；`Planner` 在 portfolio 缺失 total_value/cash 时 fail-safe 跳过订单生成（避免“无输入却造单”的口径脑裂）。
  - ✅ 已落地：TradeGate 离线对照报告支持同日多 `workflow_id` 的最新证据拼接（prefix_latest），并会过滤空 signals CSV（避免 Universe 为空导致对照失败）。
  - ✅ 已落地：系统概览页展示 “TradeGate 离线对照摘要”（只读事实，不在 UI 内发明交易语义）。
  - ✅ 已落地：Web 读取 DataUpdateScheduler 任务历史使用统一的目录解析（PathManager/`resolve_history_dir()`），避免“任务确实运行但 Web 历史为空”的假象。
  - ✅ 已落地：TradingPlan 页面“证据与诊断”默认展示人类可读摘要；原始 JSON 仅在需要时展开查看（避免“像代码”）。
  - ✅ 已落地：训练/协调链路已清除随机/假行情数据路径；训练数据必须来自本地文件输入（缺失则 fail-fast，避免“看起来能跑但不真实”的脑裂）。
  - ✅ 本批落地（Phase C1）：DataUpdateScheduler 的 RL_TRAINING 通过 `zservices/ai/rl_training_scheduler.py`（migration shim）委托到 `zservices/training/rl_training_runtime.py`（canonical），会写入 `runtime_data/training_history.json`（status=completed/failed）并落盘 `runtime_data/training_runs/<run_id>/manifest.json`，同时产出可回放的模型工件指针（默认不进入生产消费，遵守 `facts → governed artifacts → enforce`）。
  - ✅ 已落地：周度离线评估 horizons 强约束至少包含 `5/20/60`，避免“只跑 5 日导致权重证据缺失”的空评估问题。
  - ✅ 已落地：计划生成 diagnostics.position_sizing_preview（本地 OHLCV 波动率证据），并在 trading_plan_governed_*.json 的 governance.position_sizing 写入 仓位治理证据（governed artifacts only，不覆盖默认消费者）。
  - ✅ 已落地：governed artifacts 的 governance.position_sizing 已输出明细（baseline/final/vol/weights/annualization），并有回归测试保护。
  - ✅ 已落地：缺数据可观测 skip 回归保护（index_data_missing/offline_eval_missing）。
  - ✅ 已决策：PositionSizer 的“组合优化”仍含非本地 SSOT 假设（协方差/波动率等）；本轮明确不接入生产交易语义，仅保留为后续 shadow 证据闭环候选。

- 注记（2026-01-09，事实说明；不作为“方案承诺”的替代）：`TRADING_PLAN_OFFLINE_EVAL` 当前以 `runtime_data/trading_plan_offline_eval_last.json` 作为评估 SSOT，并将“只读事实摘要”写入 `runtime_data/evolution_monitor_history.json`（监控用途，不改变交易行为）。
- 注记（2026-01-09，事实说明）：per-trader 计划输入在可用时会携带 `candidate_pool.stock_selection_snapshot_paths`；计划生成会尝试从快照 SSOT 派生 `signals` evidence，以避免离线评估出现 `empty_universe`。

- 文档与实现对齐原则（防“实施随意/文档失真”）：
  - 本文件用于固化“当前事实 + 目标态契约 + 可执行工作项”；每完成一批关键落地，必须同步更新：实施状态/剩余项/验证命令。
  - 若 README/旧设计文档与代码事实冲突：以 `DESIGN.md` + 本文件 + 代码事实为准，并在本文件记录“为何偏离/如何迁移/何时清理”。

- B3-2  配置（默认）：
  - `max_candidate_eval_per_trader=60`（候选评估上限；不是订单数）
  - `candidate_ohlcv_lookback_days=180`（本地 OHLCV 回看窗口，按自然日）
  - `max_orders_per_trader=3`（每个 trader 的最终可执行订单上限）

- Anti-Split 检索（证据，避免脑裂开发）：
  - 检索关键词（<=10）：`TeamDecisionCoordinator` / `trading_plan_generation_service` / `TRADER_PLAN_EXPORT` / `scheduler_trader_plan_export` / `DoubleLayerArbitrator` / `SignalConverter` / `offline_eval` / `cap_factor` / `trade_gate_service` / `market_env_judge`
  - 关键命中（<=10）：
    - `zservices/trading/trading_plan_generation_service.py`：`generate_trading_plan_for_date`、`TeamDecisionCoordinator`、`_build_team_signals_from_trader_models`
    - `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`：`_collect_plan_files` 调用 `generate_trading_plan_for_date`
    - `zservices/trading/trading_plan_generation_service.py`：`TeamDecisionCoordinator`（双层仲裁官目标态；替代 legacy DoubleLayerArbitrator，legacy 文件已删除）
    - `zcore/signal_to_order.py`：`SignalConverter`
    - `strategies/risk/risk_manager.py`：`RiskManager`
    - `zservices/trading/trade_gate_service.py`：`TradeGateService`
    - `zservices/market_env/*`：MarketEnv 训练/评估/服务实现（供后续 Layer-1 宏观预算使用）
    - `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`：引用 canonical `zservices/trading/signal_generation_service.py` 做 signals CSV 导出（符合 DESIGN.md 单入口约束；非待清理）

- 关键补充(本轮 Phase B3 背景, 避免脑裂):
  - legacy `StrategyArbiter`（命名体系与生产链路不一致）已删除；其“权重/仲裁语义”由 canonical `TeamDecisionCoordinator` 在 `trading_plan_generation_service.py` 内通过“离线评估 SSOT + MarketEnv 证据”实现并落盘（可回放/可观测）。
  - 历史：曾存在 strategies/double_layer_arbitration.py（DoubleLayerArbitrator）；现已删除（git rm），以 canonical team pipeline 为准。
  - Phase B3 推荐: 保留"双层仲裁思想"作为中央协调器语义, 但 canonical 实现必须落在 `zservices/trading/*` 并由 `TradingPlanGenerationService` 唯一入口驱动; UI/脚本只能触发/展示落盘事实。

## 1) 范围/约束
- A 股 long-only（不做空）。
- 类型命名约束（SSOT）：`share.types.TraderType` == `share.types.business_types.TraderType`（团队角色 stable/trend/opportunistic/explorer）。MarketEnv 风格枚举使用 `share.types.market_environment_types.MarketEnvTraderStyle`；策略风险画像使用 `share.types.business.strategy_types.StrategyRiskProfile`；禁止再新增同名 TraderType。
- 系统只生成次日交易计划，不对接交易所，不自动下单。

## 2) 三条业务流程对照（README vs 代码事实 vs 业务期望）
- README 旧设计（愿景叙事）：
  - 选股官为不同 trader 输出适配股票集合（供训练/研究）。
  - 各 trader 产出少量最优交易信号/计划；再经仲裁/风控/仓位等模块融合，落盘次日计划。
- 当前代码事实（可运行主链路）：
  - daily_workflow 任务链（当前代码）：数据采集→股票池→基本面→（对手盘监控 ∥ 智能选股）→Trader计划导出→信号导出（基于计划）。
  - 计划导出入口：DataUpdateTaskType.TRADER_PLAN_EXPORT 调用 `zservices/trading/trading_plan_generation_service.py` 的 canonical 方法生成落盘文件。
- 业务期望（本轮方案 B 目标语义）：
  - CandidatePool（候选池/训练输入）可以大；ExecutionPlan（可执行订单）必须小且可解释、可回放、可评估。
  - daily_workflow 只负责串联需要按时间触发的步骤；模块内部数据传递（例如读取 SSOT 快照）属于自动执行，不必强行挂到 daily_workflow。

## 3) SSOT 落盘事实（路径/命名/格式）
- 交易日历（唯一 SSOT）：`trad_data/unified/trading_calendar.csv`
  - `trad_data/unified/calendar_cache/trading_calendar.db` 为 cache/遗留物（允许删除/重建），不得作为真值读取。
- 选股快照（按 trader）：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - 含 selected_symbols 与 scores（同序对齐），作为候选事实 SSOT。
- 交易信号 CSV：`runtime_data/daily_signals/*.csv`（含 signals_history）。
- 交易计划：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_{trader}.json`
  - plan_metadata.generator_id（默认：`...:tp_v2_team_pipeline`）。
  - trading_plan.orders：可执行订单集合（必须小）。
  - signals：证据字段（list），每行至少含 symbol/target_position；用于离线回放与评估，不改变执行语义。
  - diagnostics：证据/可观测字段（不改变执行语义），当前包含 `market_env`（大盘概率输出）与 `data_freshness`（本地 OHLCV 覆盖/最新日期）。
- 离线评估报告（TradingPlan）：`runtime_data/trading_plan_offline_eval_last.json`（+ history 目录）。
  - Phase C3：成本口径一致性：计划落盘必须包含 `plan_metadata.cost_model`；离线评估默认从 plan 复用 commission/slippage，并在报告里记录 `cost_model_source`（避免口径脑裂）。
  - A 基线：cash（全程空仓）；B 基线：equal_weight（同 universe 等权）；C：index（可选，无成本口径）。
  - horizon：5/20/60（按交易日历切片；无日历则按目录日期回退）。

## 4) 串联（daily_workflow）vs 自动执行（模块内部）
- daily_workflow 串联：定时触发数据采集/选股/计划导出/信号导出等任务（信号导出基于已落盘计划）。
- as_of_date 对齐：STOCK_SELECTION 会把请求日期对齐到本地 SSOT 可用交易日（metadata.as_of_date_resolution 可回放），下游 TRADER_PLAN_EXPORT / SIGNAL_GENERATION 自动跟随该日期，避免产空。
- 重跑策略：daily_workflow 的 TRADER_PLAN_EXPORT 默认 force_regenerate，允许同日重复执行覆盖生成 trading_plan 文件，避免陈旧 no_signals。
- 模块内部自动：`TRADER_PLAN_EXPORT` 读取选股快照 paths 与治理建议，生成计划并落盘；无需在 daily_workflow 再重复实现交易决策逻辑。
- 周期性证据任务（不阻塞生产链路）：`trading_plan_offline_eval`（默认周日 04:10）。

## 5) 下一步（从 A 到 B 的落地路线）
- A（已完成/进行中）：移除 tp_v0 与 candidate_symbols legacy；固化 CandidatePool≠订单；计划落盘可回放。
- B（下一阶段）：把 trader→仲裁/融合→风控/仓位→落盘串到生产入口；统一成本模型与评估口径，避免线上/回测脑裂。

## 5.1) 关键澄清：是否需要新增“团队统一计划文件”（避免脑裂）

- 结论：
  - **不新增新文件名**（例如 `trading_plan_team.json`），优先复用既有稳定契约：`trading_plan_default.json`。
  - 收益：避免多默认口径/多消费者导致脑裂；减少 UI/脚本兼容面。
- 现状（代码事实）：
  - canonical 命名已稳定：`zservices/trading/trading_plan_generation_service.py`
    - 单 trader：`trading_plan_{trader_type}.json`
    - default：`trading_plan_default.json`
  - 调度器导出入口：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`
- Phase B 语义建议：
  - `trading_plan_default.json` = **团队融合后的最终可执行计划（Team Final，默认消费者）**
  - `trading_plan_{trader}.json` = **各 trader 的计划/信号工件（Evidence/Artifacts，用于回放/评估/排障）**

## 5.2) Phase B 契约（Contract-First）

- 目标：让 “trader→融合/仲裁→风控/仓位→落盘” 成为可测试、可回放、可演进的稳定契约，
  而不是散落在 daily_workflow/UI 的临时逻辑里。
- Trader 输出（建议最小稳定口径）：
  - 每个 trader 输出 `signals: {symbol -> {target_position, confidence?, edge_score?, reasoning?}}`
  - 约束：A 股 long-only，`target_position` 必须在 `[0, 1]`。
- 融合/仲裁输出（建议）：
  - `team_signals`（用于 `SignalConverter` 生成可执行 orders）
  - `diagnostics`（权重、门禁结果、过滤原因、版本号；证据字段，不改变订单语义）
- 最终计划输出（保持现有最小稳定口径）：
  - `trading_plan_default.json`：`orders` 必须小、可解释；`signals` 作为证据字段可回放。

## 5.3) Phase B 仲裁/融合：复用评估（避免脑裂）

- 历史说明（避免调研误导）：
  - legacy `StrategyArbiter` / `DoubleLayerArbitrator` 已删除（git rm），不再存在“可接回”的实现面；仅保留其“分层仲裁思想/可取语义”，并迁移到 `zservices/trading/*` 的 canonical 契约与实现中。
- 推荐落地路径（先能跑、再变强）：
  - B1：先落地 “多 trader 输出 + 最小融合器”（确定性、可测、基于本地 SSOT）
  - B2：在 canonical `TeamDecisionCoordinator` 内复用 “离线评估 SSOT + MarketEnv evidence” 推导权重（证据可回放、落盘可观测），并用 `SignalConverter` 生成 A 股 long-only 可执行 orders（不再依赖 UI/legacy Planner 语义）。
  - B3：把“双层仲裁语义（Layer-1 weights/risk budget + Layer-2 executable orders）”固化为 `zservices/trading/contracts/*` 的契约与测试，而不是把 legacy 文件接回去（不做无证据重构）。

## 6) 工作阶段/工作项（让方案可落地）

- Phase A（已落地，过渡闭环）：
  - 目标：先把“生产落盘事实 SSOT + 可回放/可评估证据”做成稳定基座，避免 daily_workflow 自己造交易语义。
  - 已完成要点：
    - 删除 `tp_v0`/`candidate_symbols` legacy（CandidatePool 不再被等权转订单）。
    - `TRADER_PLAN_EXPORT` 统一走 `zservices/trading/trading_plan_generation_service.py` canonical 入口生成 `trading_plan_{trader}.json`。
    - 计划 JSON 追加 `signals` 证据字段（可回放/可评估），并落盘离线评估报告 SSOT（cash/equal_weight，horizon=5/20/60）。
    - Phase B3-3：`SIGNAL_GENERATION` 不再生成交易语义，仅从 `reports/trader_plans/{as_of_date}/trading_plan_*.json` 导出 signals CSV（供 UI/审计/离线对照）。
  - 现状说明（必须承认）：
    - 已升级 “tp_v2_team_pipeline”：`TeamDecisionCoordinator` 优先以本地 OHLCV 派生 per-trader signals，并融合为 team signals；若本地行情缺失/无法加载，则会在 diagnostics 明确记录 `fallback_mode`，并可观测回退到 B1（分数派生），保证闭环可跑但不静默切换。

- Phase B（已落地：真实团队式链路；后续仅做增强/证据闭环）：
  - 目标语义：每个 trader 基于 CandidatePool（训练输入）产出少量最优信号/订单候选 → 融合/仲裁 → 风控/仓位治理 → 落盘次日计划。
  - 已完成工作项（按依赖顺序，facts）：
    - 调研并复用 “trader 能力”：`traders/trader_manager.py` + `strategies/ai_traders/*` 是否已具备可调用的“生成信号/计划”入口（避免脑裂新作）。
    - 补齐 “仲裁/融合” 现实入口：若仓库内无可用 arbitrator 模块，则先定义最小可用融合器（可回放、可评估、确定性），并在后续替换为更强实现。
    - 风控/仓位：复用已有治理逻辑（例如 `zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py` 的 `position_size_governed` 口径，以及 `market_env_judge_service` 的风险评估/推荐仓位），统一到 trading_plan 生成链路。
    - 统一成本模型：线上评估与回测共用 commission/slippage 口径（避免“回测很好看、线上评估口径变了”的脑裂）。

## 6.1) 最优 0-3 单落盘规则（数量不是目标，赚钱能力才是）

- 约束（用户确认）：
  - 每个 trader 的最终可执行订单 0-3（允许 0）。
  - A 股 long-only：不得出现负仓位/做空。
- Phase B1 最小可落地规则（确定性、可回放）：
  - 每个 trader：按 `score` 降序取 Top-3，并丢弃 `score<=0` 的项。
  - default(team)：对各 trader 的 Top-3 做融合打分，再取 Top-3。
    - 建议：`team_score = max(score_by_trader) + consensus_bonus`（被多个 trader 同时选中加分）。
  - 仓位分配：按融合权重归一化分配（受 `max_position_size`/`target_gross_exposure` 约束）。
- 证据字段（必须落盘）：
  - `signals[].source_traders` / `signals[].team_score` / `signals[].rank_reason`
  - Phase B2：`signals[].trader_weights` 与 `diagnostics.arbitration_weights`（记录离线评估权重证据/缺失原因）

## 6.1.1) Phase B2：离线评估证据加权（已接入/进行中）

- 输入 SSOT：
  - 选股快照：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - 离线评估报告：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
- 权重规则（最小稳定口径，contract-first）：
  - 优先使用 horizon=60（缺失则回退 60/20/5 的第一个可用结果），以 `candidate.total_return - equal_weight.total_return` 作为主要权重信号。
  - 缺失/无效证据时使用 **中性权重**（不阻断产出），并在 `diagnostics.arbitration_weights.reason` 记录缺失原因。
  - Score 全部非正时必须 `no_signals`（禁止候选池静默等权变订单）。

## 6.2) 自进化/晋升策略（发布级切换，禁止运行时自动晋升）

- 总原则（DESIGN.md）：先证据、后切换；禁止运行时开关自动晋升/回滚默认消费者。
- MoE：先补齐 shadow 周对照 + 监督学习 baseline（90 天窗）→ 用证据推动晋升。
- RL：先清除随机/假数据，确保完全本地数据化 → shadow 对照 → 才允许生产消费。
- Web 展示（只做可读状态，不发明新规则）：训练开始/结束时间、状态、产物路径、run_id。

## 6.3) 测试治理清单（避免回归到废弃语义）

- 必须同步更新/删除：任何仍在断言 “candidate_symbols => 等权订单” 的测试。
- 必须新增/保留：
  - `CandidatePool != orders` 回归：default/team 计划不允许对候选池等权下单。
  - `long-only` 回归：任何 trader/default 的 `target_position` 必须 >=0。
  - `0-3 单` 回归：每个 trader/default 的 `orders` 数量必须 <=3。
- 最低质量闸门（Backup Checkpoint）：无产物语法检查必须通过。

## 6.4) 安全删除/清理清单（必须闭环）

- 删除纪律：先全局检索引用 → 替代路径验证 → `git rm` 闭环 → 容器内最小回归测试。
- 本轮明确要保持禁止：`tp_v0`/`candidate_symbols` legacy 支持（已删除，不允许复活）。

## 7) Anti-Split（针对“团队式链路”的调研结论）

- 已确认存在/可复用：
  - 交易员入口：`traders/trader_manager.py`（stable/trend/opportunistic 交易员装配）。
  - 市场环境与风险画像：`zservices/market_env/market_env_judge_service.py`（risk_level/recommended_position_size 等）。
  - 仓位治理痕迹：`zservices/jobs/data_update_scheduler/scheduler_selection_mixin.py`（position_size_governed 等字段）。
  - TradeGate：`zservices/trading/trade_gate_service.py`（门禁事实落盘）。
- 历史说明：曾存在 legacy 仲裁实现（`StrategyArbiter` / `DoubleLayerArbitrator`），现均已删除（git rm），以 canonical team pipeline 为准（避免“接回 legacy”导致脑裂）。

## 8) 关键调研结论：交易计划生成存在“多入口/多语义”脑裂风险（必须收敛）

- 结论（先给结论）：
  - 当前仓库同时存在两条“交易信号/交易计划”路径：**UI 路径** 与 **生产调度路径**。
  - UI 路径里存在“更接近真实交易”的组件（portfolio-aware 的 Planner / SignalConverter / 再平衡/门控），但该路径不是 production SSOT，且存在潜在“绕过本地数据/绕过 canonical 契约”的风险。
  - 长期最优方案必须收敛为：**唯一 canonical 决策中枢（team pipeline）→ 唯一默认消费者（`trading_plan_default.json`）**；UI 只读展示/触发 canonical 入口，不得自行拼装交易语义。

- 证据（代码事实）：
  - 生产导出入口：`TRADER_PLAN_EXPORT` → `zservices/trading/trading_plan_generation_service.py`（canonical）。
  - 历史：UI 交易计划页曾直接调用 DoubleLayerArbitrator/Planner 生成交易语义（已删除；现 UI 只触发/展示 canonical 产物）。
  - `strategies/planner.py` 明确包含更复杂的真实交易语义（现金缓冲、分批执行、风险检查、换仓/减仓/增仓等 action 语义，且可注入 PositionSizer / OpponentAnalyzer / SignalConverter）。
  - `zcore/signal_to_order.py` 的 `SignalConverter` 明确处理 A 股一手（100 股）与“先卖后买/资金约束/持仓差分”的订单生成逻辑。

- 收敛原则（长期最优）：
  - **Planner/SignalConverter/PositionSizer 等“真实交易语义”必须被纳入 canonical team pipeline**（而不是留在 UI 的“演示路径”里）。
  - UI/脚本只能做：触发某个 canonical 入口 + 展示落盘事实（SSOT/evidence），禁止发明决策逻辑与兜底假数据。

## 9) AI 角色与关键交易模块（全面盘点：设计 vs 实现 vs 是否进入生产主链路）

- AI 角色注册中心（已实现/可发现）：`strategies/ai_role_registry.py`
  - Trader（4）：Stable/Trend/Opportunistic/Explorer（事实：生产主链路 B3-2 仅使用 Stable/Trend/Opportunistic 的“确定性 + 本地 OHLCV”推断；部分训练/数据准备辅助方法仍存在 random/mock 占位，需在训练链路启用前清理）。
  - Analyzer：FundamentalAnalyzer / OpponentAnalyzer
  - Selector：StockSelector（生产主链路已使用）
  - Arbitrator：TeamDecisionCoordinator（✅ 已进入生产主链路：`tp_v2_team_pipeline`）
  - Manager：MarketEnvJudge / RiskManager（实现存在；是否进入当日 plan 生成需要在 Phase B3 明确接入）
  - Optimizer：GeneticOptimizer（偏训练/研究链路）

- Web 页面可见的“AI 角色/模块”（事实来源 = 落盘 SSOT；缺失则空态，不猜测）
  - 系统概览页：`zui/pages/system_overview_page.py`
    - Universe 规模/快照日：读取 `runtime_data/stock_pool_last.json`
    - 选股快照(trader->symbols/scores)：读取 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
    - MoE 周对照决策：读取 `runtime_data/stock_selection_moe_weekly_compare_last.json`
    - MoE 训练摘要：读取 `runtime_data/moe_training_history.json` + 任务历史（`data_update_history/*`）
  - 基础股票池页：`zui/pages/stock_pool_stats_page.py`
    - Universe 口径与缓存状态：读取/展示 `runtime_data/stock_pool_last.json`（并可触发构建）
    - CandidateGeneration 落盘快照：读取 `runtime_data/candidate_symbols_by_trader.json`（含 shadow）
  - 交易计划页：`zui/pages/trading_plan_page.py`
    - 计划生成/历史展示：只读 `reports/trader_plans/{YYYY-MM-DD}/trading_plan_*.json`
    - MarketEnvJudge：UI 仅展示 `plan.diagnostics.market_env` 等落盘证据；计划生成链路会在 canonical 入口内用本地指数数据生成 MarketEnv evidence（用于权重 bias + governed 风险预算），UI 不得在页面内发明交易语义/风控规则
  - MoE shadow 周对照页：`zui/pages/stock_selection_moe_weekly_compare_page.py`
    - SSOT：`runtime_data/stock_selection_moe_weekly_compare_last.json`（+ history/）
  - TradeGate 审核页：`zui/pages/trade_gate_review_page.py`
    - SSOT：`runtime_data/trade_gate_offline_compare_last.json`（+ history/）+ ack marker
  - MarketEnv 回滚审批页：`zui/pages/market_env_review_page.py`
    - SSOT：`runtime_data/market_env_auto_rollback_last.json`（+ history/）+ ack marker
  - 进化监控页：`zui/pages/evolution_monitoring_page.py`
    - 依赖 `evolution_monitor` 服务注入（✅ 已接入：DI key=`evolution_monitor`）
    - SSOT：`runtime_data/evolution_monitor_history.json`（JSON 快照；个人使用优先）
    - 当前不作为“交易计划生成”主链路依赖（仅监控/展示），避免监控故障影响产出

- 代码事实：AI 角色元数据（registry）与实际实现存在漂移（需显式记录，避免脑裂调研）
  - `zcore/introspection/system_introspector.py:get_registered_ai_roles()` 依赖 `strategies/ai_role_registry.py`
  - ✅ 已接入：SystemIntrospection 页面新增“AI角色/Registry”页签，只读展示 `strategies/ai_role_registry.py` 注册清单，并明确标注“非 SSOT/仅供调研”（避免误导生产语义）。
    - ✅ `implementation_file` 已全部可定位（由 `tests/unit/strategies/test_ai_role_registry_impl_files_exist.py` 回归保护）；registry 仍非 SSOT，以生产调用点为准。

- 角色/模块接入矩阵（以“调用点 + 落盘 SSOT”为准；README/registry 仅作参考）
  - 说明：`✅=生产主链路`，`🟡=只读展示/证据链/实验链`，`❌=当前未接入/不可用`

| 角色/模块 | 主要职责 | 输入（本地 SSOT） | 输出（本地 SSOT） | Web 可见 | 主链路状态 | 关键备注/风险 |
|---|---|---|---|---|---|---|
| Universe / StockPoolManager | 垃圾股过滤，形成 Universe | `trad_data/*` + `stock_basic` 等快照（本地） | `runtime_data/stock_pool_last.json` | ✅ | ✅ | 单一口径；缺字段需“跳过+可观测”，禁止产空 |
| CandidateGeneration | 生成各 trader 的候选集合（训练/研究输入） | Universe（内存/缓存） | `runtime_data/candidate_symbols_by_trader.json`（+ shadow） | ✅ | ✅ | 候选≠订单；候选可大 |
| FundamentalAnalysis | 基本面分析摘要（为候选预收敛/解释） | 本地基本面/行情快照 | 写入任务 metadata（`data_update_history/*`），非稳定 SSOT | 🟡 | ✅(链路中) | 目前不形成独立 SSOT 文件；如需长期复用需补落盘契约 |
| OpponentAnalysis（对手盘验证） | 监控/验证 OpponentAnalyzer（不阻断决策） | 预测历史（若存在；通常来自 Mongo 已落盘验证记录） | 写入任务 metadata（非稳定 SSOT） | 🟡 | 🟡 | ✅ 已实现：`zservices/jobs/opponent_validator_service.py`；无 Mongo/无记录时返回 `status=skipped`（可观测），不阻断主链路 |
| StockSelector（MoE） | 选股：trader→symbols/scores | Universe + 本地行情/基本面子集 | `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` | ✅ | ✅ | 已间接使用 `MarketEnvJudgeService`（选股链路内） |
| TradingPlanGenerationService（tp_v2_team_pipeline） | 生成 trading_plan_*.json（团队融合→风控→订单） | 选股快照 + 离线评估证据（可缺） | `reports/trader_plans/{date}/trading_plan_*.json` | ✅ | ✅ | 默认计划=team final；禁止候选等权下单；long-only |
| TeamDecisionCoordinator | team signals 融合器（deterministic） | 同上 | 写入 plan.diagnostics + signals evidence | ✅(经 plan 展示) | ✅ | Phase B3-2：per-trader signals 由 Stable/Trend/Opportunistic/Explorer 的确定性规则（输入=本地 OHLCV）生成；Explorer 已生产化（纯本地/确定性），可产出 0-3 单信号/订单证据 |
| SignalConverter + PaperTradingPortfolio | 可执行订单生成（A股 long-only + 一手 + 先卖后买 + 资金/持仓差分） | signals + account snapshot（本地/输入；缺失时用 deterministic default 并落盘来源） | trading_plan.orders | ✅ | ✅ | 订单语义已收敛到 canonical（不再由 UI/legacy Planner 生成） |
| SignalGeneration（导出） | 把 trading_plan_default.json 导出为 CSV 证据 | `reports/trader_plans/*/trading_plan_default.json` | `runtime_data/daily_signals/*.csv`（+ history） | ✅ | 🟡 | 仅证据导出；不再生成交易语义 |
| TradingPlanOfflineEval | 离线评估证据（A:cash / B:equal_weight / C:index可选） | `reports/trader_plans` + 本地行情/日历 | `runtime_data/trading_plan_offline_eval_last.json`（+ history） | ✅(概览/审计) | 🟡 | 不改变交易行为；为权重/晋升提供证据 |
| TradeGateService | 门禁事实输出（facts/preview/governed/enforce） | signals/plan + 规则版本 | `runtime_data/*trade_gate*`（facts/compare） | ✅ | 🟡 | 目前默认不改变交易行为（preview/facts-only） |
| MarketEnvJudgeService | 市场环境概率输出 + 回滚治理 | 本地指数数据 | `runtime_data/market_env_auto_rollback_last.json`（+ history） | ✅(审批页) | 🟡 | ✅ 已接入为证据：计划生成会写入 `plan.diagnostics.market_env`，并用于（1）trader 权重 bias（可回放）与（2）governed artifacts 的 `cap_factor/position_sizing`（证据明细落盘；默认消费者是否切换由发布级决策） |
| DoubleLayerArbitrator | 双层仲裁思想的 legacy 实现 | N/A | N/A | ❌ | ❌ | ✅ legacy 文件/测试已删除；仅保留“思想/语义”，并迁移到 `zservices/trading/*` 的 canonical team pipeline |

- 接入现状（代码事实，避免被 README/元数据误导）：
  - 市场环境官：已在“选股链路”中被间接使用
    - `zservices/jobs/data_update_scheduler/scheduler_stock_selection.py` 通过 `strategies/stock_selector_moe.create_stock_selector` 构造选择器；该选择器内部会使用 `MarketEnvJudgeService`（`zservices/market_env/market_env_judge_service.py`）参与 MoE 分配/特征。
    - 交易计划生成链路已落盘 `plan.diagnostics.market_env`（证据口径、可回放；本地 SSOT only），并用于：
      - trader 权重 bias（落盘 `diagnostics.arbitration.offline_eval.market_env_bias`）
      - governed artifacts 的 `cap_factor/position_sizing`（证据明细落盘；默认消费者是否切换由发布级决策）
  - 历史：legacy 复现脚本/测试已删除（git rm），避免回归到非 canonical 入口。
  - 订单语义：`TradingPlanGenerationService` 统一使用 `SignalConverter` 生成可执行 orders（A 股 long-only + 一手 + 先卖后买 + 资金/持仓差分），并通过 `TradeGateService` 输出门禁证据事实（默认不改变交易行为）。

- 已识别的“角色元数据漂移”（已部分收敛；仍需持续校准）：
  - ✅ `implementation_file` 路径漂移已收敛（missing_count=0，且有回归测试防回退）。
  - ✅ 已决策：registry 的 capabilities/data_requirements 漂移不影响生产链路（仅用于展示/检索）；本轮不做对齐，避免引入新的角色/能力语义。
  - SystemIntrospection 页面当前未展示 registry 清单；如要展示，必须只读 + 标注“非 SSOT”。

- 关键交易模块（已实现，需纳入“最优交易流程”的骨架）：
  - 市场环境：`zservices/market_env/market_env_judge_service.py`（概率输出、风险等级、回测/验证适配器等）
  - 风控：`strategies/risk/risk_manager.py`
  - 仓位定尺：`zcore/position_sizing/*`（统一仓位/组合优化/环境策略）
  - 订单生成：`zcore/signal_to_order.py`（资金/持仓/一手规则）
  - 交易计划生成：`strategies/planner.py`（portfolio-aware + 可插拔组件）
  - 门禁（SSOT）：`zservices/trading/trade_gate_service.py`（facts/preview/governed/enforce 的进化纪律在 DESIGN.md 约束）
  - 选股服务封装（契约）：`zservices/trading/stock_selection_service.py`（明确“不得生成随机字段”；market_data 缺失则空态）

## 10) 最优长期交易流程设计（以“真实赚钱/可回放/可进化”为唯一目标）

- 总原则（与 DESIGN.md 一致）：
  - 本地数据 SSOT 优先；禁止运行时开关晋升；影响交易行为必须先有离线对照证据。
  - A 股 long-only：任何信号/计划不得产生负仓位或做空语义。

- 目标态流程（端到端，team 决策中枢）：
  - 数据采集（SSOT）→ Universe（核心股票池）→ CandidateGeneration（候选池）→ StockSelector（按 trader 输出 scores）→
    Trader 团队（各自产出 0-3 单可执行 signals，portfolio-aware）→
    双层仲裁（宏观/中观：MarketEnv + 历史表现权重；微观：冲突解决/组合约束/再平衡）→
    RiskManager + PositionSizer（统一口径）→ TradeGate（facts→preview→governed→enforce）→
    TradingPlan 落盘（default=team final；per-trader=artifact/evidence）→ Offline Eval/训练闭环（证据驱动晋升）。

- “双层仲裁官”是否作为中枢的推荐（军师意见，给理由）：
  - 推荐保留“**双层仲裁（Two-layer arbitration）**”的语义：它天然匹配“宏观风险预算/权重”与“微观组合/执行可达性”的分层职责。
  - 历史：曾存在 strategies/double_layer_arbitration.py（DoubleLayerArbitrator）；现已删除（git rm），以 canonical team pipeline 为准。
  - 最优路线是：在 `zservices/trading/*` 内落地一个 **TeamDecisionCoordinator（canonical）**，吸收 double-layer 的分层思想，并复用现有稳定组件（MarketEnvJudgeService/SignalConverter/TradeGateService + governance artifacts），最终让 `trading_plan_generation_service.py` 成为唯一入口。

## 11) Phase B3（长期最优）工作阶段/工作项（会持续更新）

- 结论小结（B3 的目标与非目标）：
  - 目标：把"交易语义"固定在 canonical team pipeline（`TradingPlanGenerationService`）里，并让每一步都能落盘/回放/对照（证据驱动晋升）。
  - 非目标：不让 UI/脚本/候选列表/等权规则产生交易语义；不做运行时开关晋升；不把 NEWS/POLICY 作为必需依赖。

- B3-0 契约先行（必须）：
  - 在 DESIGN.md 与本文件固化 TeamDecisionCoordinator 的 I/O 契约（TraderSignals / ArbitrationResult / GateFacts / TradingPlan）。
  - 明确哪些产物是 SSOT，哪些只是 evidence；明确 fail-fast 规则（缺 SSOT 不得静默降级为“等权下单”）。

- B3-1 收敛入口（先消除脑裂）：
  - UI 交易计划页仅触发/展示 canonical 产物；禁止 UI 直接调用 DoubleLayerArbitrator/Planner 生成“另一套交易语义”。
  - 将 Planner/SignalConverter/PositionSizer 的真实交易能力接入 canonical team pipeline（并以本地 portfolio/成本模型为输入）。
  - `signal_generation_service.py` 的等权信号仅保留为 baseline evidence（或后续被 TraderSignals 彻底替代），不再作为交易语义来源。

- B3-2 trader 信号生产化（清除随机/假数据）：
  - stable/explorer 等 trader 的 random/mock 路径清零；限定最小数据域为本地 OHLCV + 交易日历（其余因子按证据逐步纳入）。（已处理：StableTrader.prepare_data 禁止 random/mock，需注入 data_loader；并有回归测试保护）。
  - 每个 trader 输出 0-3 单“可执行信号”（不是“给多少股票就下多少单”），并落盘可回放 evidence。

- B3-3 仲裁/风控/仓位统一口径：
  - 仲裁使用 MarketEnvJudge 的概率输出与 TradingPlan offline_eval 的历史证据（权重/风险预算）。
  - 风控/仓位统一到 RiskManager + PositionSizer；门禁统一由 TradeGateService 输出事实并生成对照证据（enforce 必须证据充分）。

- B3-4 评估/晋升闭环（发布级决策）：
  - 统一线上评估与回测的成本口径（commission/slippage），避免“回测好看、线上口径变了”的脑裂。
  - 晋升/回滚严格按 DESIGN.md 的发布级与证据规则执行，不做 UI 开关晋升。

### 11.1) Phase B3 详细设计（用于后续实施，不靠口头约定）

- B3-0（Contract-First）详细工作项（设计→后续实施）：
  - 目标：把会影响交易语义的 I/O 固化到 `zservices/trading/contracts/*`（DESIGN.md 已约束），避免"实现先行导致契约漂移"。
  - 最小稳定契约（建议以 dataclass 表达，并提供 JSON mapping；只列关键字段）：
    - `TraderSignal`（evidence）：
      - `symbol: str`
      - `target_position: float`（A 股 long-only，必须在 `[0, 1]`）
      - `source_traders: list[str]`（可选）
      - `score_by_trader: dict[str, float]`（可选）
    - `TradeGateFact`（facts-only/preview）：
      - `trade_enabled: bool`
      - `decision: str`（PASS/BLOCK/… 取值受控）
      - `reason: str`
      - `evidence: dict`
      - `gate_version_id: str`（默认 `gate_v0`）
    - `TradingPlanPayload`（SSOT；默认消费者）：
      - `plan_metadata: {as_of_date, trader_type, generator_id, cost_model{commission, slippage, transaction_cost_rate}}`
      - `trading_plan: {status, total_value, orders[]}`（orders 必须小）
      - `signals: TraderSignal[]`（证据字段；允许为空）
      - `diagnostics: dict`（证据字段；只允许本地 SSOT 可回放事实）
      - `trade_gate: TradeGateFact`（facts-only/preview）
  - 回归验收（必须可自动化）：
    - `trading_plan_default.json` 必含：`plan_metadata.cost_model`、`trade_gate.gate_version_id`；
    - long-only + CandidatePool != orders 必须有回归测试覆盖（见 B3-7）。

- B3-1（入口收敛/反脑裂）详细工作项（设计）：
  - 目标：收敛"生成交易语义"的唯一入口为 `zservices/trading/trading_plan_generation_service.py`。
  - 清点对象（必须给出引用点清单，避免误删）：
    - UI 页：只允许触发任务/展示/导出，不得直接 new Planner/SignalConverter 生成交易语义；
    - Scheduler：所有计划导出任务必须委托到 canonical 入口；
    - Scripts：只允许 CLI 包装/迁移 shim（薄委托），不得新增业务规则。

  - B3-2（4 trader 信号生产化）详细工作项（设计）：
    - 目标：Stable/Trend/Opportunistic/Explorer 都必须在"纯本地 OHLCV + 交易日历"下确定性地产出 0-3 单 signals（或显式 `no_signals`）。
    - 已落地：ExplorerTrader 生产化（确定性、本地 OHLCV、long-only）。
    - ✅ 已落地：对 Stable/Trend/Opportunistic 做"随机/mock 清点"并补齐回归：production 计划生成链路只消费传入的本地 OHLCV；Opportunistic 的 legacy int 输出已在 canonical adapter 处 long-only 化（避免隐含 short/sell 语义）。

- B3-3（仲裁/风控/仓位）详细工作项（设计，先证据后晋升）：
  - B3-3A facts-only：MarketEnv 概率输出、离线评估权重证据、门禁建议统一写入 `plan.diagnostics`/`trade_gate`（不改变 orders）。
  - B3-3B governed artifacts：触发条件下生成 `trading_plan_governed_*.json`（不覆盖默认消费者），供人工审阅。
  - B3-3C enforce（发布级）：只有离线对照证据充分时才允许启用；严禁 UI 开关晋升。

  - B3-3D PositionSizer 本地化（必须前置，避免(非本地 SSOT 假设)进入交易语义）：
    - 目标：只使用本地 SSOT（OHLCV + 交易日历 + portfolio/account 快照 + cost_model）计算波动率/风险预算/仓位缩放；同输入必须确定性输出，并把关键中间事实写入 diagnostics 便于回放。
    - 输入（契约视角）：symbols（来自 team/trader signals）、本地 OHLCV、trading_calendar、portfolio/account_config、risk_profile（如有）、MarketEnv 概率输出（如有）、plan_metadata.cost_model。
    - 计算口径（推荐默认，后续可证据驱动升级）：
      - 波动率：优先用日收益率（close-to-close）计算，窗口建议 60/180；年化系数基于交易日历（而不是固定 252 的硬编码）。
      - 协方差：初期允许对角近似（仅用各自波动率）+ 保守缩放，把真正协方差矩阵优化作为后续 governed 阶段能力（必须有离线对照证据再晋升）。
      - 约束：A 股 long-only；总仓位/单票上限/现金缓冲（由 `TradingPlanGenerationConfig` + `SignalConverter` + governance artifacts 的统一口径输出，不在 UI/脚本重复造规则）。
    - 缺失策略（强约束）：本地行情缺失时允许降级到 facts-only（不改变 orders），但必须在 diagnostics 写明 missing_inputs 与 fallback_mode；禁止静默生成看起来合理的权重。
    - 落盘与可回放：把 position_sizing.method、vol_windows、annualization_basis、inputs_coverage、constraints_applied 等写入 plan diagnostics；governed artifacts 可额外写入更详细的 per-symbol sizing 明细。
    - 最小回归验收：新增/更新单测覆盖 long-only、不触网、缺数据不炸且可观测、同输入确定性输出（hash/快照对比）。
  - 停止条件：PositionSizer 若仍依赖非本地 SSOT 的协方差/波动率假设，则不得进入 enforce；最多输出 preview evidence。

- B3-4（评估/晋升闭环）详细工作项（设计）：
  - Trader 权重证据 SSOT：`runtime_data/trading_plan_offline_eval_last.json`（+ history），优先 horizon=60；缺失必须可解释（diagnostics）。
  - Gate 晋升证据 SSOT：`runtime_data/trade_gate_offline_compare_last.json`（+ history）+ ack marker（人工确认），支持 facts→preview→governed→enforce 的发布级推进。
  - 口径一致性：离线评估/回测必须优先复用 `plan_metadata.cost_model`（缺失需记录 source=defaults），避免口径脑裂。

### 11.2) B3 后续实施的"最小验证→停止条件"模板（写入每个工作项）

- 最小验证（容器内）：
  - `python tools/checks/smart_syntax_check.py --force`
  - `pytest -q tests/unit/zservices/test_trading_plan_generation_evidence.py`
- 停止条件（任一命中就暂停扩大改动）：
  - 任一处出现"候选列表→等权下单/隐式造假字段"回归
  - 任一处出现"触网取数进入交易语义路径"
  - 计划/评估 SSOT 口径不一致且无法用证据解释

## 12) 下一轮实施计划（本轮确认：先对齐文档→再落地；同步测试与清理）

- 结论小结（本轮实施目标）：
  - ✅ 已完成：对手盘监控任务不再因缺模块/导入失败产生红灯（缺数据返回 skipped）。
  - ✅ 已完成：AI 角色 registry 的 `implementation_file` 路径已对齐（有回归测试防回退）；system introspection 是否展示 registry 作为后续可选项。
  - 同步测试与安全清理，防回归到“UI 自造交易语义/监控任务异常失败”。

- B3-5 对手盘监控链路（已完成，监控不阻断生产决策）：
  - 代码位置：`zservices/jobs/opponent_validator_service.py` + `zservices/jobs/data_update_scheduler/scheduler_training_mixin.py::_execute_opponent_analysis`
  - 行为：优先读取 Mongo 已落盘验证记录做周度汇总；无 Mongo/无记录/依赖缺失 → `status=skipped`（写入 task.metadata，可观测），不阻断 daily_workflow
  - ✅ 已补齐最小单测：`tests/unit/zservices/test_opponent_validator_service.py`（无 Mongo -> skipped）

- B3-6 AI 角色 registry `implementation_file` 漂移（已完成）：
  - 已对齐：`strategies/ai_role_registry.py` 的内置角色 `implementation_file` 均可定位
  - 回归测试：`tests/unit/strategies/test_ai_role_registry_impl_files_exist.py`
  - ✅ 已决策（本轮不做）：与生产链路实际约束（NEWS/POLICY 非强制等）的对齐留待后续文档清理；当前 registry 不作为生产门禁来源。

- B3-7 测试与安全清理（防回归 + 去噪）：
  - ✅ 新增：`tests/unit/zservices/test_trading_plan_generation_evidence.py`（MarketEnv cap -> governed artifacts；`trade_gate.gate_version_id=gate_v0` 回归保护）
  - ✅ 新增：`tests/unit/strategies/test_stable_trader_no_mock_data.py`（StableTrader.prepare_data 禁止 random/mock；需注入 data_loader）
  - 测试治理：
    - 保持“UI 不自造交易语义”的冒烟测试覆盖核心路径；
    - 对监控类任务（OpponentAnalysis/TradeGate/MarketEnv）补齐“缺数据不炸/可观测 skip”的回归测试。
  - 安全删除纪律（执行前必须完成引用清单与验证）：
    - 优先删除“确定无引用且已被替代”的脚本/模块；
    - legacy DoubleLayerArbitrator 已删除（git rm），避免被 tests/工具链复活导致回归。

- 本轮最小验证清单（容器内）：
  - 无产物语法检查（最低闸门）
  - `pytest -q`（只跑新增/相关测试文件；避免扩大回归面）

## 13) 双层仲裁官目标态（canonical: `zservices/trading/*`）

- 目标一句话：
  - 保留“双层仲裁思想”，但不复用/不晋升 legacy DoubleLayerArbitrator；
    双层仲裁官的 canonical 实现以 `TradingPlanGenerationService` 的 team pipeline 为准，
    由 `TRADER_PLAN_EXPORT` 统一触发，确保可回放/可评估/可进化。

- Contract-First（最小稳定口径；不新增远程依赖）：
  - 输入 SSOT：
    - Candidate/score（选股快照）：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
    - 离线评估证据（权重来源）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
    - 治理建议（可选，来自 workflow metadata）：`plan_inputs.*.governance`
  - 输出 SSOT：
    - 交易计划（默认消费者）：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_default.json`
    - 交易计划（trader）：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_{trader}.json`
    - 证据字段（不改变交易行为）：每个 plan JSON 内包含 `signals`（list）与 `diagnostics`（dict）
    - 门禁事实（facts-only，不改变交易行为）：每个 plan JSON 内包含 `trade_gate`（dict，含 `trade_enabled/decision/reason/evidence/gate_version_id`）
  - 强约束：
    - A 股 long-only：不得产生负 `target_position`；
    - CandidatePool != orders：禁止把候选列表等权变订单；
    - 本地化与可回放：不得触网取数；同输入必须确定性输出；
    - 演进纪律：任何影响交易行为的 gate 必须先 shadow/evidence 产物闭环，不允许运行时开关晋升。

- 阶段任务（Phase B3 后续，按“先证据、后晋升、再清理”顺序）：
  - B3-5（已落地）：`trade_gate` facts-only 输出已写入计划 JSON（默认 `gate_v0`），并有回归测试保护（不改变交易行为）。
  - B3-6（清理，已完成）：已删除 legacy DoubleLayerArbitrator 及其工具/测试引用，防止回归到非 canonical 入口。
    - 已删除：`strategies/double_layer_arbitration.py`、`tools/reproduce_decision.py`、`tests/strategies/test_double_layer_arbitration.py`
    - 已清理：`tests/core/strategies/test_strategy_base.py` 中 legacy 测试段
  - B3-7（回归）：补齐最小回归测试，确保 future tests 不会把 legacy 复活：
    - `trade_gate` 字段存在且 `gate_version_id=gate_v0`；
    - `plan_metadata.generator_id` 为 `...:tp_v2_team_pipeline`；
    - long-only + CandidatePool != orders 不回归。

- 补充：交易计划 `diagnostics` 新增 `market_env_trader_suggestion`（shadow only）。

## 14) Phase C：训练/优化/回测/晋升（把“自进化能力”做成可回放 SSOT）

- 结论小结（先给结论）：
  - 训练/优化/回测验证属于“交易能力”的一部分：没有可回放的训练→评估→晋升闭环，就谈不上可进化的生产系统。
  - 但训练链路允许随机性 ≠ 允许假数据：必须纯本地数据、可复现（seed 可追溯）、结果可回放；生产链路仍保持确定性，只通过“晋升 SSOT + 发布级推进”间接受影响。
  - Direction-1（清理假数/随机数污染面）与 Direction-2（MarketEnv→风险预算/仓位）都要做：按 `facts → governed artifacts → enforce` 的证据闭环推进，不做 UI 开关晋升。

  - 现状事实（as-of 2026-01-10，避免脑裂）：
    - ✅ MoE 训练：`DataUpdateTaskType.MOE_TRAINING` 已接入 runtime（`zservices/training/moe_training_runtime.py`），训练历史落盘：`runtime_data/moe_training_history.json`（+ history）。
    - ✅ MarketEnv 训练：DataUpdateTaskType.MARKET_ENV_TRAINING 已升级为真实训练 runtime（`zservices/market_env/training_runtime.py`），产物写入 `models/registry/models/*.pkl` 并注册版本；训练运行事实/历史落盘（`runtime_data/market_env_training_runs/*/manifest.json` + `runtime_data/market_env_training_history.json`）。
    - ✅（本轮目标态，方案B / 高价值）：MarketEnv 训练闭环（指数→训练→产物→生产消费）
      - 业务目标：用本地指数 OHLCV 训练出可回放/可解释的 MarketEnv 模型版本，为 `cap_factor`（风险预算缩放）提供证据来源。
      - 演进纪律：默认不直接改变交易行为；只在 governed artifacts 并行产物中应用，后续经离线对照 + ack 才允许 enforce。
      - 输入 SSOT（只读本地）：
        - 指数日线：`trad_data/unified/raw/index/daily/{symbol}_daily.csv`
        - 交易日历：`trad_data/unified/trading_calendar.csv`（用于窗口切片/对齐）
      - 输出 SSOT（可回放）：
        - 训练运行事实：`runtime_data/market_env_training_runs/<job_id>/manifest.json`
        - 训练运行历史：`runtime_data/market_env_training_history.json`（+ history）
        - 模型产物与版本注册：`models/registry/models/<version_id>.pkl` + `models/registry/versions.json`
      - 版本选择口径：先用“最新版本=当前版本”（`ModelRegistry.get_current_version`）；若未来引入 champion 指针，必须先在本文件固化 SSOT 字段再落地。
      - 训练输入范围（你已确认训练指数组合；窗口我来定）：
        - index_universe 默认：`000300.SH` + `000905.SH`（若本地存在可附加 `000001.SH/000852.SH`）
        - window_days 默认：730（约 2 年；若本地数据不足则自动缩小并在 manifest 记录 actual_window）
      - 可解释 `label_mapping`（替代当前 `label % n` 任意映射，防止不可解释/不可治理）：
        - 对每个聚类簇计算统计：20日收益（return_20d）与 20日波动（vol_20d）
        - 映射规则（确定性 + 一对一）：最高波动→`HIGH_VOLATILITY`；最低波动→`LOW_VOLATILITY`；剩余簇中最高收益→`TREND_UP`；最低收益→`TREND_DOWN`；最后→`NEUTRAL`
        - 该 mapping 必须写入模型文件（pkl）与 run manifest，保证回放可复现
      - 核心字段选择（你让我们二选一）：
        - 选 `cap_factor` 作为核心治理字段（0~1 的风险预算缩放，跨模块可组合/可治理/可回放）
        - `recommended_position_size` 仅作为派生展示/解释字段（不作为 SSOT 的核心稳定字段）
    - ✅ Trader RL 训练（Phase C1，二级火箭落地）：`DataUpdateTaskType.RL_TRAINING` 已接入 canonical runtime（`zservices/training/rl_training_runtime.py`），并通过 shim 保持导入面稳定：
      - 数据源（只读本地 SSOT）：股票 OHLCV（`trad_data/unified/raw/stock/daily/{symbol}_daily.csv`）+ 交易日历（`trad_data/unified/trading_calendar.csv`）。
      - 训练分两阶段（避免“只训单标的”的伪闭环）：broad（多股票泛化训练）→ fine（按 trader 的 candidate_symbols_by_trader 微调）。
      - 产物落盘（可回放）：`runtime_data/training_runs/<run_id>/manifest.json` + `runtime_data/training_history.json`（事实汇总）+ 模型产物指针（模型实际落盘路径由 PathManager/IModelArtifactStore 决定，默认 `/app/models/*`）。

- Contract-First：Phase C 的“可回放 SSOT”清单（已固化；以 DESIGN.md 第 19 节为准）：
  - 训练计划 SSOT（已存在）：`config/training_schedule.json`（唯一计划来源）。
  - ✅ 训练历史 SSOT（已升级为 run_id 级事实汇总）：`runtime_data/training_history.json`（list[dict]；每条至少包含 `run_id/trader_type/status/window_days/seed/manifest_path/artifact_id/metrics`；失败同样落盘，供回放/审计/晋升证据使用）。
  - 评估证据 SSOT（已存在）：
    - TradingPlan 离线评估：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
    - TradeGate 离线对照：`runtime_data/trade_gate_offline_compare_last.json`（+ history + ack）
    - MarketEnv 回滚审批：`runtime_data/market_env_auto_rollback_last.json`（+ history + ack）
  - ✅ 晋升/切换证据 SSOT（已存在，避免“口头晋升”）：
      - `runtime_data/promotion_evidence_last.json`（+ history）：汇总“候选→证据→建议晋升/建议回滚”的决策事实；仅用于 Web 审核与发布级决策参考，禁止在运行时自动切换/晋升。
        - ack（人工已阅）落盘：`runtime_data/manual_review_ack.json`（KV 快照） + `runtime_data/promotion_ack_history.jsonl`（append-only）

- Direction-1：清理假数/随机数污染面（不删能力，只删污染源）
  - C1-1（调研/证据）：全局清点 `np.random/random/synthetic/dummy/placeholder` 引用点，按“生产/训练/回测/实验”分区并列出引用清单（防误删）。
    - 生成清单（建议每次做 Direction-1 改动前后都跑一次）：
      - `python tools/checks/random_usage_report.py`
      - `--out runtime_data/audit_random_usage_last.json`
    - 当前已定位的高风险命中（as-of 2026-01-10；仅列关键点，后续用脚本生成全量清单 SSOT）：
      - ✅ 已清理：删除 `zservices/autogen/enhanced_evolutionary_optimizer.py`（随机模拟适应度/实验污染源） + 删除其唯一引用者 `zservices/autogen/evolution_zoned.py`（含模拟 env/strategy/evaluator 兜底）。
      - ✅ 已清理：删除 `zservices/jobs/optimization_scheduler.py`（死代码且含“模拟 `AIEvolutionaryFramework` 兜底”，易产生假证据/脑裂风险）。
      - `zservices/autogen/parameter_optimizer.py`：已禁止无 ai_framework 的随机适应度模拟；run_optimization 会记录 seed/seed_source 并使用实例 RNG（可复现）。
      - ✅ 已修复：`zservices/data/gap_analysis/mixins/api_mixin.py` 抽样改为确定性（`sha256(salt|symbol)` 稳定排序取前 N），避免同输入不同诊断/日志不可复现。
      - ✅ 已修复：`autogen/generator.py` 与 `zservices/autogen/generator.py` 统一使用实例 RNG（支持 seed），移除 secrets 依赖并消除全局 random 调用，提升可复现与可回放。
      - ✅ 已修复：`strategies/evolutionary_optimizer.py` 与 `strategies/risk/optimizer.py` 随机抽样改为实例 RNG（可选 seed），并在参数优化元数据中落盘 seed/seed_source，提升可复现与可回放。
      - ✅ 已收敛：`zservices/utils/random_utils.py` 改为迁移期 shim（重导出 `zcore/utils/random_utils.py` 的唯一实现），避免两套 set_global_seed 口径脑裂。
      - ✅ 已修复：`zservices/market_env/model_management.py` 训练 job_id 生成去随机（不再使用 `np.random.randint`）；`zservices/market_env/training_runtime.py` 去全局 random/np.random seed 且 job_id 不再使用 uuid4。
      - `strategies/ai_traders/reinforcement_learning.py`：已禁止随机/合成 OHLCV 的 __main__ 入口；EvolutionManager 使用 rng/seed 驱动随机性（可复现）。
      - `strategies/ai_traders/role_training/utils.py`：`_create_placeholder_model`（训练占位已禁止：fail-fast；后续需实现真实训练产物）。
      - `strategies/hyperparameter_optimizer.py`：指标使用随机数生成（实验污染源；不得作为真实评估/晋升证据）。
      - ✅ 已清理：删除 `zservices/market_env/backtest_validator.py`（全模拟/随机“伪回测/伪预测”，且无代码引用点；为避免假证据污染与未来误接入）。
  - C1-2（实现）：删除或隔离“合成行情/假数据生成器”；训练/回测必须提供本地数据路径，缺失则 fail-fast（禁止用随机 OHLCV 继续跑）。
  - C1-3（可复现）：训练链路保留随机性但必须可复现：seed/超参/数据窗/特征版本必须落盘到训练 SSOT。
  - C1-4（回归保护）：新增“生产链路禁止导入实验训练模块”的回归测试（import surface guard），防止未来误把实验链路接回生产。

- Direction-2：MarketEnv → 风险预算/仓位（若对业务有利，分阶段晋升）
  - C2-A facts-only：在 `plan.diagnostics` 写入 MarketEnv 概率输出 + `recommended_position_size`（或 cap_factor）建议；不改变 orders。
  - C2-B governed artifacts：把 cap_factor 应用到 `trading_plan_governed_*.json`（只并行产物，不覆盖默认消费者），供人工审阅与离线对照。
  - C2-C enforce（发布级）：✅ 已收敛为“发布级切换”（符合 DESIGN.md）：是否让默认消费者 prefer governed artifacts 由 `DataUpdateScheduler/TRADER_PLAN_EXPORT` 的任务元数据 `prefer_governed_output` 决定（默认随 `gate_version_id == gate_v1_governed_artifacts`）；Web 的 ack 只记录“已阅事实”，不得在运行时自动切换/晋升；回滚方式：`git revert` + 重新生成计划（`gate_version_id` 仍作为证据字段保留）。

- Phase C 最小验证（容器内，避免扩大回归面）：
  - 无产物语法闸门：`python tools/checks/no_pyc_syntax_gate.py`
  - 相关 pytest：`pytest -q tests/unit/zservices/test_trading_plan_generation_evidence.py tests/unit/zservices/test_trading_plan_generation_missing_inputs.py`
