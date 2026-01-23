# RFC-0005：评价/评分/奖励机制收敛（A/B/C 三线统一，证据优先，避免假能力）

- 结论小结（先结论）
  - 目标：把仓库内分散的“评价/评分/奖励”机制收敛为 3 类（A/B/C），并建立清晰边界，避免多口径并存导致的复杂度与脑裂。
  - A（Evidence / SSOT）是唯一可信“赚钱证据”来源：必须基于可回放回测执行语义（T+1 open）+ 成本口径（commission/slippage）+ 历史落盘。
  - B（FitnessPolicy）是唯一统一的“标量化评分口径”：输入仅来自 A 的真实指标（可含数据质量诊断惩罚），输出可解释的 fitness_score + breakdown，并可版本化/可回滚。
  - C（Training Step Reward）仅用于训练过程的 step reward/收敛诊断：不得冒充交易证据，不得直接用于晋升/权重。
  - UI 只读展示：分别展示 A（证据）/B（评分解释）/C（训练诊断，明确 training-only），并提供“人能看懂”的最小信息集。

---

## 1) 背景（事实）

- 现状：仓库内存在多套“评分/排名/奖励/综合得分”实现并行，且有不同的默认权重与口径：
  - 例如：`composite_score`、`overall_score`、`rank_models`、训练 reward、参数优化 reward 等。
- 风险：
  - 多口径并存会导致“同一模型/策略在不同页面/模块显示不同结论”，削弱可解释性与可治理性；
  - 训练域/模拟环境若存在随机/默认值兜底，会污染“证据链路”，误导自进化与权重评估。

---

## 2) 业务场景覆盖（S1–S6）

- S1 生产赚钱闭环（SSOT→计划→评估→晋升→ack）
- S2 回测/离线评估（可回放证据）
- S3 Trader/团队权重评估与校准（monitoring-only→可晋升）
- S4 训练期优化（RL/SL）：训练收敛 + 训练后模型选择
- S5 模型选择/晋升/回滚（治理）
- S6 UI 清晰展示（只读、可解释、可行动）

---

## 3) A/B/C 三类机制定义（Contract-first）

### A. Evidence / SSOT（唯一可信证据）

- 输入：
  - 本地行情/特征（SSOT），交易日历（SSOT），成本口径（SSOT：commission=0.00012，slippage=0.0002 默认），以及交易计划/信号（SSOT）。
- 输出（SSOT）：
  - `portfolio_history` / `trade_history` / `order_history`（可回放）
  - 核心指标：total_return、annualized_return、sharpe_ratio、max_drawdown、trade_count 等
  - 数据质量诊断：缺失交易日/缺 bar/universe drop ratio 等
  - 成本口径来源：`cost_model_source`
- 红线：
  - 禁止随机数/默认值伪造（例如缺 portfolio_value 就用线性增长兜底）进入 A；
  - 缺数据必须 `status=no_data/error`（fail-fast），不得“看起来像真的”。

### B. FitnessPolicy（统一评分口径：标量化 + 可解释）

- 输入：
  - A 的真实 `PerformanceMetrics`（以及可选 data_quality/coverage 诊断）
- 输出：
  - `fitness_score`（float，可为负）
  - `breakdown`（字段贡献拆解，便于 UI 可读）
  - `policy_version_id`（例如 `fitness_v1`）
- 约束：
  - 默认不混入“业务输入分数”（选股分数/估值偏差分等）；这些属于策略输入或 metadata，用于解释，不作为统一 fitness 的直接来源。
  - B 的 Phase-1 为 monitoring-only（先落盘与展示，不改变生产决策）；Phase-2 才允许替换旧的评分/晋升逻辑。

### C. Training Step Reward（训练过程奖励）

- 适用：
  - RL 训练步进奖励、收敛性诊断、超参搜索等训练过程内部信号。
- 禁止：
  - 作为“赚钱证据”；
  - 直接驱动生产晋升/权重切换（必须经 A→B 证据闭环）。

---

## 4) UI 展示（人能看懂的最小信息集）

- 页面 A（证据评估）
  - status、时间窗、universe 规模、成本口径快照、核心 5~7 个指标、与基线对照、数据缺口摘要。
- 页面 B（FitnessPolicy）
  - fitness_score、breakdown（贡献拆解）、policy_version_id、与上次/基线差异。
- 页面 C（训练诊断，training-only）
  - reward 曲线、episode 统计、loss/entropy 等（明确标注不用于晋升证据）。

---

## 5) 迁移计划（分阶段，避免业务能力下降）

- Phase 1（监控期，0 风险）
  - 引入 B（FitnessPolicy）并在证据报告中落盘/展示 breakdown；不改变任何晋升/权重决策。
  - 对旧评分口径保留 diagnostics-only 对照窗口（便于验证与回滚）。
- Phase 2（收敛期）
  - 将生产链路中“排名/晋升/权重评估”统一改为消费 B 的 fitness_score（仍保留旧口径对照一段窗口）。
- Phase 3（清零期：删除才算完成）
  - 清理重复实现与同名不同义的 RewardMechanism/评分器；禁止新引用；确认无消费者后删除。

---

## 6) 风险与回滚

- 风险：
  - 评分口径替换过早导致行为变化；
  - 训练域/模拟路径误入证据链路导致污染。
- 缓解：
  - Phase-1 monitoring-only；
  - A 强制 fail-fast/no_data；
  - 任何行为改变只允许通过发布级（代码+git）推进，默认回滚 `git revert HEAD`。
