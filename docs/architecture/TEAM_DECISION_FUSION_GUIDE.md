# Team Decision Fusion Guide

## 0. 结论小结

- 本文档是当前 **4 Trader 团队交易决策融合** 的正式说明入口。
- 目标不是改选股层，而是回答一个更靠近赚钱的问题：在不同市场环境下，`stable / trend / opportunistic / explorer` 这 4 个 Trader 的观点该如何融合，才能让**团队正式计划**更赚钱、更稳。
- 当前推荐路线固定为：
  - 先做 **可解释、可回放、可回退** 的权重/门控研究；
  - 再决定是否把研究结果推进到会影响团队正式计划的 apply 口径；
  - 不得新建第二套交易计划、第二套评估口径、第二套 Team 决策主链。

## 1. 适用范围

- 只作用于 **交易决策融合层**。
- 只允许影响：
  - 当前 canonical `trading_plan_final.json` 中的 Trader 融合权重；历史目录若仍有 `trading_plan_default.json`，只按已退役历史物理文件事实理解，不再作为运行时读回入口
- 不允许影响：
  - 每个 Trader 的独立计划 `trading_plan_{trader}.json`
  - 选股 recommendation 规则
  - 正式交易执行语义

## 2. 当前必须复用的闭环

- 数据下载：`zservices/data/download_facade.py`
- 选股快照：`runtime_data/stock_selection_history/{YYYY-MM-DD}_stock_selection_by_trader.json`
- 交易计划生成：
  - `zservices/trading/trading_plan_generation_service.py`
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_team_signals.py`
- Team 权重落盘：
  - `runtime_data/trading_plan_arbitration_weights_last.json`
- 当前冠军 fair25d：
  - 唯一入口：`resolve_current_research_fair25d_evidence(...)`
  - 运行索引：`runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json`
  - 根目录全局 `trading_plan_offline_eval_last.json/history` 已退役，不得恢复为权重或读板 SSOT。

人话：团队融合必须长在现有赚钱主链上，不得在外面再搭一层新系统。

## 3. 不可破坏的硬约束

- 不新增第二套回测/评估口径；所有赚钱证据都必须复用 `RealDailyBacktestEngine` 的 T+1 开盘执行语义。
- 不改变选股层 recommendation 规则。
- 默认行为不变：不开启 apply 时，团队正式计划不应被静默改写。
- 计划生成与离线评估必须 filesystem-only + local SSOT，禁止隐式下载。
- 所有动态权重方案都必须支持一键回退到静态权重。
- 当 offline-eval 因计划覆盖率、数据质量、证据质量、缺失或过期而不能产出正式权重时，团队正式计划应直接回退到四个正式 Trader 等权；不得沿用旧窗口权重继续驱动当天计划。人话：证据不稳时用简单等权，不用旧权重冒充稳健。

## 4. 当前推荐路线

### 4.1 先做的路线

- **Contextual Bandit / 规则权重研究**
  - 根据市场环境和近期表现动态调整 4 个 Trader 的权重
  - 必须可解释、可回放、可离线对照

### 4.2 后做的路线

- **RL Gate**
  - 把`何时听谁/听多少`作为策略学习问题处理
  - 只有在研究证据、门禁与回滚路径足够厚时才允许推进

## 5. 当前实施边界

- 任何 Team Gate / Trader 权重策略：
  - 只能增强现有 `TeamDecisionCoordinator`
  - 不能替代现有正式交易计划主链
- 团队正式计划可以被 gate/apply 研究影响
- 单 Trader 计划只作为：
  - 原始观点
  - 复盘证据
  - 权重学习输入

## 6. 证据与产物

- 权重事实：
  - `runtime_data/trading_plan_arbitration_weights_last.json`
- 门控/长窗研究建议使用：
  - sandbox root
  - 独立 `runtime_data/reports`
- 研究结论必须回答：
  - 开启 apply 后是否更赚钱
  - 最大回撤是否更稳
  - 是否可回退

## 7. 历史来路

- 本文由历史阶段的 Team 决策融合研究文档压缩迁移而来。
- 若需要追历史设计拆解、阶段讨论或旧实验来路，统一查看：
  - [stock_selection_training_history_archive.md](/G:/gp/trad/docs/archive/stock_selection_training_history_archive.md)
  - [rl_mainline_history_archive.md](/G:/gp/trad/docs/archive/rl_mainline_history_archive.md)
