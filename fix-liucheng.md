# fix-liucheng.md

- 结论小结：
  - daily_workflow/DataUpdateScheduler 应该只做时间计划串联；交易语义必须来自团队式链路（trader→融合/仲裁→风控/仓位→落盘），而不是把候选池等权变订单。
  - 当前生产落盘入口以 TRADER_PLAN_EXPORT → trading_plan_generation_service 为准；已移除 tp_v0/candidate_symbols legacy，CandidatePool 仅作为候选事实输入。
  - 交易计划落盘 JSON 追加 signals 证据字段（可回放/可评估），不改变交易行为；离线评估报告落盘为 SSOT（cash/equal_weight 基线，horizon=5/20/60）。

## 1) 范围/约束
- A 股 long-only（不做空）。
- 系统只生成次日交易计划，不对接交易所，不自动下单。

## 2) 三条业务流程对照（README vs 代码事实 vs 业务期望）
- README 旧设计（愿景叙事）：
  - 选股官为不同 trader 输出适配股票集合（供训练/研究）。
  - 各 trader 产出少量最优交易信号/计划；再经仲裁/风控/仓位等模块融合，落盘次日计划。
- 当前代码事实（可运行主链路）：
  - daily_workflow 任务链：数据采集→股票池→基本面→对手盘→选股→信号→计划导出。
  - 计划导出入口：DataUpdateTaskType.TRADER_PLAN_EXPORT 调用 `zservices/trading/trading_plan_generation_service.py` 的 canonical 方法生成落盘文件。
- 业务期望（本轮方案 B 目标语义）：
  - CandidatePool（候选池/训练输入）可以大；ExecutionPlan（可执行订单）必须小且可解释、可回放、可评估。
  - daily_workflow 只负责串联需要按时间触发的步骤；模块内部数据传递（例如读取 SSOT 快照）属于自动执行，不必强行挂到 daily_workflow。

## 3) SSOT 落盘事实（路径/命名/格式）
- 选股快照（按 trader）：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - 含 selected_symbols 与 scores（同序对齐），作为候选事实 SSOT。
- 交易信号 CSV：`runtime_data/daily_signals/*.csv`（含 signals_history）。
- 交易计划：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_{trader}.json`
  - plan_metadata.generator_id（默认：`...:tp_v2_team_pipeline`）。
  - trading_plan.orders：可执行订单集合（必须小）。
  - signals：证据字段（list），每行至少含 symbol/target_position；用于离线回放与评估，不改变执行语义。
- 离线评估报告（TradingPlan）：`runtime_data/trading_plan_offline_eval_last.json`（+ history 目录）。
  - A 基线：cash（全程空仓）；B 基线：equal_weight（同 universe 等权）；C：index（可选，无成本口径）。
  - horizon：5/20/60（按交易日历切片；无日历则按目录日期回退）。

## 4) 串联（daily_workflow）vs 自动执行（模块内部）
- daily_workflow 串联：定时触发数据采集/选股/信号/计划导出等任务。
- 模块内部自动：`TRADER_PLAN_EXPORT` 读取选股快照 paths 与治理建议，生成计划并落盘；无需在 daily_workflow 再重复实现交易决策逻辑。
- 周期性证据任务（不阻塞生产链路）：`trading_plan_offline_eval`（默认周日 04:10）。

## 5) 下一步（从 A 到 B 的落地路线）
- A（已完成/进行中）：移除 tp_v0 与 candidate_symbols legacy；固化 CandidatePool≠订单；计划落盘可回放。
- B（下一阶段）：把 trader→仲裁/融合→风控/仓位→落盘 串到生产入口；统一成本模型与评估口径，避免线上/回测脑裂。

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
  - `team_signals`（用于 Planner 生成 orders）
  - `diagnostics`（权重、门禁结果、过滤原因、版本号；证据字段，不改变订单语义）
- 最终计划输出（保持现有最小稳定口径）：
  - `trading_plan_default.json`：`orders` 必须小、可解释；`signals` 作为证据字段可回放。

## 5.3) Phase B 仲裁/融合：复用评估（避免脑裂）

- 已发现的候选实现（需证据闭环后决定是否复用）：
  - `strategies/strategy_arbiter.py`：基于 OpponentAnalyzer 的权重调整（注意 trader 命名体系需映射）。
  - `strategies/double_layer_arbitration.py`：双层仲裁（策略选择→风控→再平衡→门控），能力更强但依赖更重（StrategySelector/RiskManager/RebalancePolicy/Planner + market_data 形态）。
- 推荐落地路径（先能跑、再变强）：
  - B1：先落地 “多 trader 输出 + 最小融合器”（确定性、可测、基于本地 SSOT）
  - B2：复用 `RiskManager + Planner + TradeGateService` 做风控/仓位治理与证据落盘（避免脑裂）
  - B3：若 `double_layer_arbitration` 能证明输入契约与装配稳定，再评估是否引入（不做无证据重构）

## 6) 工作阶段/工作项（让方案可落地）

- Phase A（已落地，过渡闭环）：
  - 目标：先把“生产落盘事实 SSOT + 可回放/可评估证据”做成稳定基座，避免 daily_workflow 自己造交易语义。
  - 已完成要点：
    - 删除 `tp_v0`/`candidate_symbols` legacy（CandidatePool 不再被等权转订单）。
    - `TRADER_PLAN_EXPORT` 统一走 `zservices/trading/trading_plan_generation_service.py` canonical 入口生成 `trading_plan_{trader}.json`。
    - 计划 JSON 追加 `signals` 证据字段（可回放/可评估），并落盘离线评估报告 SSOT（cash/equal_weight，horizon=5/20/60）。
  - 现状说明（必须承认）：
    - 当前的 “tp_v2_team_pipeline” 仍是过渡实现：它主要把选股官 `scores` 映射为 `signals/target_position`，并不等价于“多 trader 团队式决策”。

- Phase B（待落地，真实团队式链路）：
  - 目标语义：每个 trader 基于 CandidatePool（训练输入）产出少量最优信号/订单候选 → 融合/仲裁 → 风控/仓位治理 → 落盘次日计划。
  - 必做工作项（按依赖顺序）：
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
- 已确认存在“仲裁/融合候选实现”（需评估契约/装配稳定性后再决定是否复用）：
  - `strategies/strategy_arbiter.py`
  - `strategies/double_layer_arbitration.py`
- 风险提示：上述候选模块依赖面较大且命名体系与 stable/trend/opportunistic/explorer 可能不一致；Phase B1 先落地最小融合器，避免无证据重构造成生产不可用。
