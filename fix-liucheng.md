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
