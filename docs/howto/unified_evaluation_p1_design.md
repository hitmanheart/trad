文件路径：docs/howto/unified_evaluation_p1_design.md
文件名：unified_evaluation_p1_design.md
文件职责：统一评估中心 P1 补强设计稿；只定义“哪些结论最值得补、为什么、从哪里来、如何保证不影响 RL 训练”，不直接落训练逻辑。

# 统一评估中心 P1 补强设计

## 1）我们想做什么 / 为什么 / 怎么验收

- 我们想做什么（目标）
  - 在统一评估中心 P0 的 4 个真钱基础指标之上，再补 3 类真正能指导后续训练改进的“稳定性/对照”结论：
    - `cross_seed_consistency`（跨 seed 稳定性）
    - `multi_window_consistency`（多窗口稳定性）
    - `baseline_delta`（相对业务基线提升）

- 为什么要做（贴近炒股赚钱）
  - 只看单次收益，很容易把“碰巧这轮好”误看成“模型真的变强了”。
  - 只看统一评估分数，也很难回答“它比当前默认方案到底更赚钱吗”“换个起点还稳不稳”“换一段市场还行不行”。
  - 这 3 类结论更接近“下一步应该加训练量、改奖励参数，还是扩大样本覆盖”的真正决策依据。

- 做完如何判断有没有用（可执行验收）
  - AI 和人工都能从统一评估读板里，直接回答：
    - 这轮只是偶发赢，还是换个 seed 也稳
    - 这轮只是某个窗口刚好好，还是多窗口都不差
    - 这轮相对 `equal_weight / incumbent / baseline` 到底多赚了多少、代价多了多少

## 2）现状 → 目标

- 当前现状（已完成）
  - P0 已把 4 个最贴真钱的基础指标纳入统一评估主链：
    - `profitability_after_fee`
    - `turnover_cost_ratio`
    - `avg_monthly_return_20d`
    - `profitable_month_ratio_20d`
  - 统一评估中心已适合做：
    - 单轮结果标准化
    - 人话指标统一透传
    - AI 消费统一字段

- 当前缺口（P1 要解决）
  - 还不能稳定回答：
    - 这轮是不是只在某个随机起点碰巧好
    - 这轮是不是只在某个窗口赚钱
    - 这轮到底有没有稳定跑赢业务基线

- 目标状态（P1）
  - 保持统一评估中心继续做“统一入口 + 统一结论字段”
  - 但不把复杂的治理/放行职责从 `offline_eval + promotion_evidence + phase25` 搬走
  - 人话：统一评估中心补“指导训练改进”的结论，不去抢“正式放行裁决”的角色

## 3）推荐补的 3 类结论

### 3.1 `cross_seed_consistency`

- 人话含义
  - 同一类训练/同一类配置，换个随机起点，结果是不是还大体靠谱。

- 为什么值得补
  - 如果某个模型只在 `seed=42` 好，换个起点就掉下去，那更像“碰巧”而不是“真学会了”。

- 推荐输出字段（先轻量）
  - `cross_seed_consistency.status`
    - `insufficient_runs / unstable / stable`
  - `cross_seed_consistency.sample_runs`
  - `cross_seed_consistency.metric_spread`
    - 推荐至少包括：
      - `profitability_after_fee_spread`
      - `trade_win_rate_spread`
      - `max_drawdown_spread`
  - `cross_seed_consistency.summary_line`

- 推荐判定口径（P1 先轻量）
  - 如果同一 trader、同一 observation、同一优化身份证下：
    - 可比较 run 数 `< 2` → `insufficient_runs`
    - 有 2+ run，且关键指标离散度较小 → `stable`
    - 否则 → `unstable`

- 推荐数据来源
  - `runtime_data/tmp/rl_training_batch/*.json`
  - `runtime_data/training_runs/<run_id>/manifest.json`
  - 只读已落盘事实，不额外重跑

### 3.2 `multi_window_consistency`

- 人话含义
  - 不是只在某一段市场时间赚钱，而是换几段窗口后，整体也还能打。

- 为什么值得补
  - 模型可能只是刚好吃到了某一段行情；这对后续真钱部署风险很大。

- 推荐输出字段（先轻量）
  - `multi_window_consistency.status`
    - `insufficient_windows / unstable / stable`
  - `multi_window_consistency.sample_windows`
  - `multi_window_consistency.positive_window_ratio`
  - `multi_window_consistency.avg_delta_vs_equal_weight`
  - `multi_window_consistency.summary_line`

- 推荐判定口径（P1 先轻量）
  - 先只读 `trading_plan_offline_eval_history`
  - 如果可比较窗口数 `< 3` → `insufficient_windows`
  - 否则看：
    - 相对 `equal_weight` 的正收益窗口占比
    - 平均 delta
    - 是否长期被少数极端窗口拉高

- 推荐数据来源
  - `runtime_data/trading_plan_offline_eval_history/*.json`
  - `runtime_data/trading_plan_offline_eval_last.json`

### 3.3 `baseline_delta`

- 人话含义
  - 当前候选方案，比“业务真正关心的基线”到底强多少、弱多少。

- 为什么值得补
  - 单看自己绝对收益没意义；真正要看的是：
    - 比 `equal_weight` 强不强
    - 比当前 `incumbent` 强不强
    - 提升是不是值得那点额外风险/换手

- 推荐输出字段（先轻量）
  - `baseline_delta.equal_weight.total_return_delta`
  - `baseline_delta.equal_weight.max_drawdown_delta`
  - `baseline_delta.equal_weight.turnover_delta`
  - `baseline_delta.incumbent.compare_score_delta`
  - `baseline_delta.incumbent.summary_line`
  - `baseline_delta.summary_line`

- 推荐基线优先级
  - 训练改进判断优先看：
    - `equal_weight`
    - 当前 `incumbent / bootstrap best-so-far`

- 推荐数据来源
  - `runtime_data/trading_plan_offline_eval_last.json`
  - `runtime_data/promotion_evidence_last.json`
  - `runtime_data/trader_rl_incumbent_registry.json`
  - `runtime_data/trader_rl_bootstrap_incumbent_registry.json`

## 4）为什么只补这 3 类，不再多做

- 推荐方案（最省心）
  - P1 只补：
    - `cross_seed_consistency`
    - `multi_window_consistency`
    - `baseline_delta`

- 为什么先不补更复杂的
  - 例如：
    - 市场阶段 / 板块阶段分层表现
    - 更复杂的稳定性统计检验
    - 更完整的因果解释
  - 原因：
    - 容易让统一评估中心过重
    - 容易和 `phase25 / promotion_evidence` 的职责重叠
    - 容易让人和 AI 同时看花眼

- 人话结论
  - 先补“最能指导下一步训练动作”的 3 类结论，不要一口气做成大而全评估平台

## 5）实施边界（必须遵守）

- 允许做的
  - 训练后汇总
  - facts-only 派生
  - 只读消费：
    - `rl_training_batch`
    - `training_runs manifest`
    - `trading_plan_offline_eval_last/history`
    - `promotion_evidence_last`

- 不允许做的
  - 不在 RL 训练过程中新增重计算
  - 不改变训练 reward 语义
  - 不把 `phase25 / promotion_evidence` 的正式放行职责搬进统一评估中心

- 人话边界
  - 统一评估中心负责“把结论说清楚”，不负责“直接替你决定上生产”

## 6）推荐落点

- 推荐落点（最省心）
  - `EvaluationResult.metadata`
    - 存放 `cross_seed_consistency / multi_window_consistency / baseline_delta`
  - `tools/show_rl_training_batch_summary.py`
    - 输出一行人话摘要
  - `phase25_verify_summary`
    - 继续保留正式放行结论，不改职责

- 为什么先放 `metadata`
  - 不需要继续膨胀 `PerformanceMetrics` 主字段
  - 更适合这 3 类“解释性 / 稳定性”结论
  - AI 读取方便，人看报告也容易

## 7）推荐实施顺序

- P1-1
  - 先补 `baseline_delta`
  - 原因：最直接、最贴业务、最容易让人看懂

- P1-2
  - 再补 `multi_window_consistency`
  - 原因：数据基础现成，和离线评估历史天然契合

- P1-3
  - 最后补 `cross_seed_consistency`
  - 原因：需要对训练批次/优化身份证做更稳定的聚合

## 8）与当前 opportunistic 长训的关系

- 当前正在跑的 `opportunistic` 双 pass 长训
  - 更适合先产出：
    - `baseline_delta`
    - 初步 `cross_seed_consistency`
  - 人话：这轮训练本身就能给 P1 提供第一批真实样本

- 但当前不建议中途介入训练
  - P1 设计应优先做训练后汇总
  - 保持本轮训练“照旧执行、训练后再分析”

## 9）一句话总结

- P0 解决的是“这轮看起来赚不赚钱”；
- P1 要解决的是“这轮是不是稳定地更会赚钱，以及下一步该往哪个方向继续训练”。
