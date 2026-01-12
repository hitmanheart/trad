# fix-wanshan.MD

- 结论小结（先给结论）
  - 本文档是‘下一阶段（以炒股赚钱为目标）’的工作总入口与交接 SSOT；新开窗口后先读本文档，再读 DESIGN.md 与 my/fix-liucheng.md。
  - 下一阶段的核心方法：证据驱动（可回放 SSOT）→ 离线对照/回测 → 发布级晋升；禁止 UI/运行时开关自动切换或 enforce。
  - 现有系统已具备‘本地数据→计划落盘→离线评估→晋升证据→Web 只读展示’的骨架；下一步重点是把‘赚钱’定义成稳定口径，并建立可重复的离线评估/回测/晋升节奏。

- 工作背景（as-of 2026-01-12）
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
untime_data/trading_plan_offline_eval_last.json（+ history 目录）
      - 评估引擎：acktest/engine/real_daily_backtest.py:RealDailyBacktestEngine（T+1 open 执行语义，强防 lookahead）
      - 统一成本口径：优先从 plan_metadata.cost_model 读取（commission/slippage）
    - TradeGate 离线对照：zservices/trading/trade_gate_offline_compare_service.py
      - 指标口径（当前实现）：total_return / sharpe_ratio / volatility / max_drawdown / trade_count
      - 产物 SSOT：
untime_data/trade_gate_offline_compare_last.json（+ history）
  - 晋升证据（facts-only）
    - 生成：zservices/trading/promotion_evidence_service.py（读取 TradingPlan 离线评估 SSOT）
    - 产物 SSOT：
untime_data/promotion_evidence_last.json（+ history）
    - Web 审核确认：
untime_data/manual_review_ack.json（KV 快照） +
untime_data/promotion_ack_history.jsonl（append-only）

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
    - acktest/engine/real_daily_backtest.py：唯一真实回测执行语义（T+1 open）
    - 	rad_data/stock_pool_manager.py + zservices/jobs/data_update_scheduler/scheduler_stock_selection.py：Universe/选股入口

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

- 设计总览（分阶段推进，避免一次跨层大改）
  - Phase D0：把赚钱口径固化为 SSOT + Runbook（不新增业务规则）
    - D0-1：明确并记录评估口径 SSOT 的字段清单（以 DESIGN.md 为准，本文件只复述，不另造字段）
    - D0-2：把如何跑一轮证据链路的命令清单固化（见本文末尾）
  - Phase D1：跑通可重复的离线评估/回测节奏（先出证据）
    - D1-1：每周固定生成 TradingPlan 离线评估 SSOT（horizons 至少 5/20/60）
    - D1-2：每周固定生成 promotion_evidence（仅供人工审核与发布级决策）
    - D1-3：Web 页展示最近一次评估指标摘要 + 生成时间 + 窗口（只读事实）
  - Phase D2：策略增强只做 governed_artifacts（不覆盖默认消费者）
    - D2-1：MarketEnv → cap_factor/仓位治理建议：先进入 	rading_plan_governed_*.json 并并行评估
    - D2-2：统一成本模型/执行语义（commission/slippage 与 RealDailyBacktestEngine 对齐）
  - Phase D3：证据充分后才考虑发布级晋升/enforce
    - D3-1：以 promotion_evidence + 人工 ack 为证据门槛，决定是否发布级切换默认消费者 prefer governed
    - D3-2：任何 enforce 回滚策略默认 git revert，并重跑计划导出生成新 SSOT

- 验证与停止条件（防止走偏/扩大回归面）
  - 必跑闸门（每次改动前后至少跑一次）
    - python tools/checks/no_pyc_syntax_gate.py
    -
uff check --select E,F,B,I,UP .
    - mypy --strict .
  - 业务证据停止条件（出现即暂停扩大改动）
    - 离线评估连续多周 candidate 明显劣于 equal_weight 且原因无法解释（先排查数据/成本口径/执行语义是否脑裂）
    - 计划生成出现无输入却造单/随机兜底/触网取数迹象（立即回滚）

- 最小可执行 Runbook（容器内命令；新 AI 按此复现现状）
  - 质量闸门（全绿）
    - docker compose exec -T app sh -lc 'cd /app && python tools/checks/no_pyc_syntax_gate.py'
    - docker compose exec -T app sh -lc 'cd /app && ruff check --select E,F,B,I,UP .'
    - docker compose exec -T app sh -lc 'cd /app && mypy --strict .'
  - 触发一次周度证据链路（离线评估→晋升证据）
    - 通过调度器跑 DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL（见 zservices/jobs/data_update_scheduler/scheduler_training_mixin.py）
