# Team Decision Fusion Guide

## 0. 结论小结

- 本文档是当前 **4 Trader 团队交易决策融合** 的正式说明入口。
- 目标不是改选股层，而是回答一个更靠近赚钱的问题：在不同市场环境下，`stable / trend / opportunistic / explorer` 这 4 个 Trader 的观点该如何融合，才能让**团队正式计划**更赚钱、更稳。
- 当前正式路线固定为四席等权；动态权重只允许在隔离研究中做前瞻验证，不得读取历史动态 SSOT 改变生产计划。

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
- 生产 Team 权重：由同日正式四席集合直接归一化为各 `25%`，不依赖运行态权重文件。
- 当前冠军 fair25d：
  - 唯一入口：`resolve_current_research_fair25d_evidence(...)`
  - 运行索引：`runtime_data/production_aligned_replay_runtime__research_current_incumbents_fair25d_*_200kacct.json`
  - 根目录全局 `trading_plan_offline_eval_last.json/history` 已退役，不得恢复为权重或读板 SSOT。

人话：团队融合必须长在现有赚钱主链上，不得在外面再搭一层新系统。

## 3. 不可破坏的硬约束

- 不新增第二套回测/评估口径；所有赚钱证据都必须复用 `RealDailyBacktestEngine` 的 T+1 开盘执行语义。
- 不改变选股层 recommendation 规则。
- 生产不存在 `off/shadow/apply` 权重开关，正式行为只有固定等权。
- 计划生成与离线评估必须 filesystem-only + local SSOT，禁止隐式下载。
- 动态权重研究只有在“过去窗口定权、随后未见窗口验收”证明费后收益或回撤优于等权后，才能通过代码发布替换本契约；不得靠运行时开关切换。
- 生产资本份额固定每席 `25%`；在 `90%` 总敞口上限下，每席最大股票敞口为总净值 `22.5%`。共享现金按席位当前市值相对敞口目标的缺口分配，超配不强卖、无机会不跨席挪用。

## 4. 当前推荐路线

### 4.1 可继续研究的路线

- **Contextual Bandit / 规则权重研究**
  - 根据市场环境和近期表现动态调整 4 个 Trader 的权重
  - 必须可解释、可回放、可离线对照

### 4.2 暂不推进的路线

- **RL Gate**
  - 把`何时听谁/听多少`作为策略学习问题处理
  - 只有在研究证据、门禁与回滚路径足够厚时才允许推进

## 5. 当前实施边界

- 任何 Team Gate / Trader 权重策略：
  - 只能增强现有 `TeamDecisionCoordinator`
  - 不能替代现有正式交易计划主链
- 团队正式计划当前不得被动态 gate/apply 研究影响
- 单 Trader 计划只作为：
  - 原始观点
  - 复盘证据
  - 权重学习输入

## 6. 证据与产物

- 正式权重事实：
  - 同日 selector 快照中的四个正式席位各 `25%`；计划 diagnostics 必须记录实际使用值。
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
