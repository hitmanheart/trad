# RL 指标扩展与成本口径对齐（训练/评估/回测）

> 本文是“工程/调度优化 + facts-only 证据链”的 SSOT 说明文档：目的是让未来新增指标（训练/评估/诊断/门禁）时，不会出现“各窗口各写一套”的脑裂。

## 1) 我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 把 RL 训练的评估指标做成“可扩展、可复核、可交接”的稳定结构。
  - 把成本相关口径（训练 proxy 成本 vs 更真实费用模型）显式落盘，避免把“看起来赚钱”误当成可上线能力。
- 为什么要做（贴近炒股赚钱）
  - 成本/滑点/撮合口径不一致时，历史回测很容易虚高；实盘一扣手续费就不赚钱，甚至回撤更大。
  - 没有稳定的指标扩展方法，新人/新窗口会就地加逻辑，导致“同一策略、不同地方算出来的指标不一样”，最终决策失真。
- 做完如何判断有没有用（可执行验收）
  - 仅凭 `README.md` 提供的入口命令，能定位最新 formal batch，并读到：
    - 4-trader 的成交诊断（action/trade_execution）
    - 真实费用对照（cost_diagnostics）
    - 同质化摘要（homogeneity summary）
    - 交接模板（handoff md）
  - 若要判断“4 个 trader 是否真的在赚不同来源的钱”，统一回看：`docs/howto/rl_role_contracts_and_style_divergence.md`
  - 若要判断“RL 指标该不该扩成全项目通用事实”，统一回看：`fix-jiaqiang-1.md` 与 `docs/architecture/PROJECT_CONTRACTS.md`

## 1.1) 与 `fix-jiaqiang-1.md` 的边界

- 本文负责什么
  - 只负责 RL 训练/评估/回测指标的落盘位置、扩展规则、成本口径。
- 本文不负责什么
  - 不把 `stock_selection_quality / score_return_calibration / position_sizing_posterior / Team Gate / profit_path_diagnostics` 再复制一套到 RL manifest。
- 当前固定原则
  - 若某个指标真正服务的是“选股质量、仓位可信度、团队调权、赚钱链条归因”，就应该优先落到该层正式 SSOT。
  - RL 训练侧最多保留 `summary / reference_path / reference_id`（摘要或引用路径，人话：只挂引用，不重算第二遍），不能重造第二套正式结论。
- 人话
  - RL 指标该管的是“这轮 RL 训练学得怎么样”；不该越界去重新定义“整个项目为什么赚钱或亏钱”。

## 2) 当前 RL 训练评估的“落盘位置”（你应该看哪里）

- 每次训练 run 的 SSOT（facts-only）
  - `runtime_data/training_runs/<run_id>/manifest.json`
    - `metrics.eval.*`：本次 eval 汇总（含 action_diagnostics / cost_diagnostics / episode_metrics）
    - `metrics.evidence_gate.*`：证据门禁（facts-only；用于“是否可当晋升证据”）
    - `metadata.reward_decomposition_report.gate_aligned_metrics`：门禁视角指标映射（人话：训练在优化什么、门禁在看什么，一眼可解释）
- 批量运行（4-trader）稳定指针（facts-only）
  - `runtime_data/tmp/rl_training_batch_last.json`
  - 同质化稳定指针：`runtime_data/tmp/rl_training_homogeneity_last.json`
  - 角色契约与最小去同质化 SSOT：`docs/howto/rl_role_contracts_and_style_divergence.md`
- 一眼汇总（防脑裂）
  - `python tools/show_rl_training_batch_summary.py --auto-mode formal`
- 交接模板（防断电/换窗口）
  - `python tools/write_rl_training_handoff.py --auto-mode formal`
  - 稳定指针：`runtime_data/tmp/rl_training_handoff/rl_training_handoff_last.md`

## 2.1) 新职责边界下的固定阅读顺序

- 先看上游
  - `runtime_data/stock_selection_quality_last.json`
- 再看中游
  - `runtime_data/score_return_calibration_last.json`
  - `runtime_data/position_sizing_posterior_last.json`
- 再看团队层与赚钱链条
  - Team Gate 正式证据
  - `runtime_data/profit_path_diagnostics_last.json`
- 最后才回到 RL 训练指标
  - `runtime_data/tmp/rl_training_batch_last.json`
  - `runtime_data/training_runs/<run_id>/manifest.json`
- 人话
  - 先判断是不是别层已经把利润吃掉了，再判断 RL 训练指标要不要继续加字段；这样最不容易把“项目问题”错写成“RL 指标问题”。

## 3) 指标扩展的“推荐规则”（防脑裂、可演进）

### 3.1 该往哪里加新指标？

按“稳定性/通用性”分两类：

1) **通用稳定指标（建议走契约）**
   - 特征：跨 backtest / offline_eval / RL / 统一评估口径 都可能使用，且长期稳定。
   - 落点：`share/contracts/unified_evaluator_schema.py::PerformanceMetrics`
   - 要求：
     - 同步更新 `METRIC_TYPE_FIELD_MAP`（归类）
     - 同步更新 `tests/contracts/test_performance_metrics_contract.py`（字段完整性）

2) **训练域诊断指标（建议走 eval.extras/diagnostics）**
   - 特征：只用于解释训练过程、诊断不交易、诊断成本差距，不作为全系统统一指标。
   - 落点（推荐）：
     - `manifest.metrics.eval.schema_version`（版本号）
     - `manifest.metrics.eval.episode_metrics`（每个 episode 的原始指标，便于未来派生更多指标）
     - `manifest.metrics.eval.cost_diagnostics.*`（成本相关诊断）
  - 原则：
    - 必须 facts-only（只从本次 eval 已有事实派生）
    - 必须写 `notes/assumptions`（避免被误解为生产口径）

3) **跨层治理指标（禁止硬塞回 RL manifest）**
   - 特征：本质上属于“选股质量 / 仓位可信度 / 团队调权 / 赚钱归因”。
   - 正式落点（必须优先）：
     - 选股质量 → `stock_selection_quality*`
     - 仓位可信度 → `score_return_calibration / position_sizing_posterior`
     - 团队调权 → Team Gate 正式产物
     - 赚钱归因 → `profit_path_diagnostics`
   - RL 侧允许什么：
     - 允许引用这些正式事实的摘要或路径
   - RL 侧不允许什么：
     - 不允许为了训练方便，在 `training_runs/<run_id>/manifest.json` 再重算一套项目级真相

### 3.3 P0（2026-03-21 起推荐优先落地）的 4 个“真钱判断优先”指标

- 我们想做什么（目标）
  - 把当前最能帮助 AI 和人工判断“这轮训练到底值不值”的 4 个指标，收口到统一评估主链可读范围。
- 为什么要做（贴近炒股赚钱）
  - 只看 `total_return / sharpe_ratio` 很容易把“高换手刷收益”误读成真实进步；也很难回答“平均每个月到底赚不赚钱”。
- 做完如何判断有没有用（可执行验收）
  - 统一评估结果里至少能稳定看到：
    - `profitability_after_fee`（扣费后收益）
    - `turnover_cost_ratio`（换手成本占比）
    - `avg_monthly_return_20d`（近似月平均收益）
    - `profitable_month_ratio_20d`（盈利月份占比）

- 推荐落点
  - `share/contracts/unified_evaluator_schema.py::PerformanceMetrics`
  - 分类建议：
    - `profitability_after_fee / avg_monthly_return_20d` → `RETURN`
    - `profitable_month_ratio_20d` → `STABILITY`
    - `turnover_cost_ratio` → `LIQUIDITY`

- 数据来源边界（必须守住）
  - `profitability_after_fee / turnover_cost_ratio`
    - 只允许来自正式训练/评估已落盘的费用诊断 facts
  - `avg_monthly_return_20d / profitable_month_ratio_20d`
    - 只允许来自 `runtime_data/trading_plan_offline_eval_history`
  - 人话：这些指标可以在训练后汇总时派生，但不要在训练中新增重计算去打扰 RL 学习

### 3.2 为什么要保存 episode_metrics？

- episode_metrics（人话：每个回合的原始结果）是“未来新增指标”的最小原料。
- 这样后续想加：
  - 更细的收益分布、尾部风险、单回合失败模式统计
  - 按标的/按回合的行为统计
  - Bayesian（贝叶斯）胜率/赚钱概率估计的输入（例如把每回合结果当作样本）
都不需要“重跑训练”才能获得基础证据。

## 4) 成本口径对齐：推荐分层推进（先诊断，再升级语义）

### Phase 0（已落地）：诊断对照，不改训练语义

- RL env 继续使用 proxy 成本（turnover/invalid_action 惩罚）
- 同时落盘“真实费用模型”的对照估算：
  - `manifest.metrics.eval.cost_diagnostics.estimated_fees_ratio_of_notional`
  - `manifest.metrics.eval.cost_diagnostics.env_cost_proxy`（明确：slippage_model=none，且是 proxy）
  - `manifest.metrics.eval.cost_diagnostics.slippage_model_enabled`（人话：这次评估到底“开没开滑点”；避免把“只有费用”误读为“包含滑点”）

### Phase 1（建议后续）：统一“成本假设契约”

- 目标：训练/评估/回测都能明确写出 cost/slippage 假设（不必立刻统一实现）
- 做法：在 `share/contracts` 增加一个小契约（TypedDict/Protocol）描述 cost assumptions，并要求：
  - 每次评估结果都必须落盘该假设（facts-only）
  - 新增成本指标时必须引用该假设（避免暗箱）

### Phase 2（建议后续）：订单生命周期/滑点逐步引入（高风险，必须单独立项）

- 目标：更贴近真实撮合（订单、撮合、T+1、滑点、最小成交单位）
- 风险：会改变训练环境语义，必须与回测/纸面交易口径同步，否则会产生新的“看起来赚钱但实盘不行”。

## 5) 为未来的贝叶斯 + 凯利（Kelly）预留什么，不实现什么

- 预留（仅设计，不实现）
  - “赚钱概率/优势（edge）估计”的输入：episode_metrics + 费用对照 + 行为统计
  - “仓位建议”的输出位置：建议将来落到 `manifest.metadata.position_sizing_diagnostics`（facts-only）而不是混进 reward
- 不建议现在就实现的原因
  - Bayes/凯利属于策略层/组合层决策，过早塞进训练 reward 容易造成模型“被硬编码牵着走”，反而学不到稳定赚钱行为。

## 6) 实施时必须同步的影响面（最小清单）

- 若新增的是 RL 训练域指标
  - 先同步本文件
  - 再同步 `README.md` 或 `docs/architecture/PROJECT_CONTRACTS.md` 中对应入口
- 若新增的是跨层正式字段
  - 先改对应层 SSOT
  - 再检查 `cloud_review / review_case_pack / review_memory / evaluation_asset_manifest / profit_path_diagnostics` 是否要补读板
- 最小验收
  - 训练侧：`python tools/show_rl_training_batch_summary.py --auto-mode formal`
  - 交接侧：`python tools/write_rl_training_handoff.py --auto-mode formal`
  - 分层复核：按 `fix-jiaqiang-1.md` 与 `docs/howto/evaluation_entrypoints.md` 的顺序读板
