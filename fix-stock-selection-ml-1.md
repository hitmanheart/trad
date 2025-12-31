# fix-stock-selection-ml-1：选股官（监督学习 + MoE）落地方案（P0–P2）

## 结论小结（军师决策）

- 先落地“监督学习的真实选股模型”，再谈 MoE 是否进入生产核心。
- MoE 目前不具备进入生产核心的前提：训练标签与特征链路存在“模拟/假数据”兜底（必须彻底清除或 fail-fast）。
- Layer-1（CandidateGeneration）负责 Universe/候选分流与成本控制；Layer-2（StockSelector）负责最终排序/选股决策；监督学习应主要落在 Layer-2。
- MoE 是“多模型融合架构”，可以作为 Layer-2 的可选实现：只有在真实标签 + 离线评估 + 灰度观测三者齐全后才允许逐步启用。

## 背景与业务目标

- 业务目标：选股官要为不同 trader_type（stable/trend/opportunistic/explorer）推送符合风格的股票，并能通过真实回测/回放证明长期有效性。
- 最高约束：严禁任何虚假/模拟数据误导生产链路；缺数据必须空态/显式降级或 fail-fast。

## 非目标（本轮不做）

- 不做“复杂 readiness gate / 自动晋升门禁”。本轮以“每周一次离线评估报表 + 人工决策”为主。
- 不追求一次性全仓类型化/全量重构；遵守最小入侵、分层合约与 SSOT。

## 依赖项：回测引擎收敛计划（逐日回测为唯一目标态）
- 本方案的标签来源（B1）与训练评估口径，依赖回测引擎收敛计划：`fix-backtest-engine-daily-1.md`。
- 同时依赖候选池治理：fix-trader-1.md（CandidateGeneration 产出 per-trader 候选池，作为模型输入）。

## Anti-Split 调研命中（关键证据）

- Layer-1（候选预收敛）：
  - `zservices/trading/candidate_generation_service.py`：严格尊重 `request.universe_symbols`，并可按 trader_type 生成候选集合与诊断。
  - `zservices/trading/trader_universe_policy.py`：按 trader_type 的候选排序（真实字段：成交额/市值/动量/波动）。
- Layer-2（最终选股）：
  - `strategies/stock_selector_moe.py`：`select_stocks(market_data, trader_type=...)` 分支调用 stable/trend/opportunistic；MoE 可选灰度。
  - `zservices/trading/stock_selection_service.py`：统一 request/response 契约，注入 universe -> StockSelector。
- MoE（融合架构 + 训练管道）：
  - `strategies/moe/moe_coordinator.py`：门控网络 + 专家模型融合，提供决策/权重/审计信息。
  - `strategies/moe/moe_training_data_pipeline.py`：从历史选股记录生成训练样本；当前存在“模拟收益率”临时实现（必须移除）。
  - `strategies/moe/feature_builder.py`：存在“基本面分析不可用则使用模拟数据”的兜底（必须移除）。
- 调度训练入口：
  - `zservices/jobs/data_update_scheduler/scheduler_training_mixin.py`：声明会调用 `zservices.training.moe_training_runtime.run_scheduled_moe_training_job`，但仓库当前未见该模块实现，属于断链风险。

## 关键问题（阻碍 MoE 进入生产核心的原因）

- 训练标签不真实：`moe_training_data_pipeline` 当前用随机数生成收益率，属于禁止项。
- 特征不真实：MoE feature_builder 在依赖缺失时会用“模拟数据”兜底，属于禁止项。
- 训练调度断链：调度器声明的 `moe_training_runtime` 未落地，导致“自进化”无法闭环。
- 可观测性不足：对外快照/契约未能明确区分“本次是否真的使用 MoE 决策”。

## 目标架构（最小入侵版）

- Layer-1（CandidateGeneration）：
  - 输入：SSOT Universe（完整模式股票池优先） + trader_types。
  - 输出：按 trader_type 的候选集合（candidate_universe_by_trader），并落盘 diagnostics。
  - 约束：只做低成本过滤/粗排序；不得引入学习/模型推理。

- Layer-2（StockSelector）：
  - 输入：每个 trader 的候选 universe + 市场数据。
  - 输出：每个 trader 的最终选股列表（stock_selection_by_trader）+ scores + used_moe(真实)。
  - 目标：把“最终排序/选股”升级为可训练、可评估的监督学习模型（优先 per-trader）。

- MoE（可选，属于 Layer-2 的实现细节）：
  - 初期作为 shadow/challenger：只生成候选评分或建议，不影响生产最终选股。
  - 仅当真实标签与离线评估闭环稳定后，才允许灰度进入生产核心。

## Contract-First（建议固化的契约/事实）

- 1）训练数据集 Manifest（建议新增落盘事实）：
  - dataset_id / as_of_date / universe_source / trader_type
  - feature_schema_version / label_schema_version
  - sample_count / drop_reason_counts
  - label_source（必须注明：真实行情 forward return / 回测回放 / 实盘成交回放）

- 2）模型产物 Manifest（建议新增落盘事实）：
  - model_id / model_type（linear/xgb/nn/moe 等）/ trader_type
  - training_window / validation_window
  - metrics（收益/回撤/换手/成本后的净收益等）
  - promote_decision（人工/自动）与原因

- 3）生产选股快照必须包含（已部分具备）：
  - universe_source / universe_size
  - candidate_generation_version_id
  - stock_selector_version_id
  - used_moe：必须反映“本次是否走 MoE 分支”（而不是仅配置开关）
  - diagnostics：字段/阈值/降级原因

## 工作项（P0–P2）

### P0（立刻做：清除假数据 + 恢复闭环可验证性）

- [x] 禁止 MoE 训练与特征中的“模拟/假数据兜底”：
  - [x] `strategies/moe/moe_training_data_pipeline.py`：删除模拟收益率实现；无真实行情则 fail-fast 或丢弃样本并计数。
  - [x] `strategies/moe/feature_builder.py`：删除“基本面不可用 -> 模拟数据”兜底；改为显式降级字段缺失，并在样本里记录缺失原因。
- [x] 补齐 MoE 训练调度入口（修复断链）：
  - [x] 落地 `zservices/training/moe_training_runtime.py`（或等价 canonical 入口），与 scheduler_training_mixin 对齐。
- [x] 可观测性增强：
  - [x] 生产选股快照里 `used_moe` 必须反映真实路径（本次是否走 MoE）。
  - [x] 落盘训练/评估报表（每周一次）最小格式确定。

### P1（可赚钱能力的核心：监督学习落地到 Layer-2）

- [x] 定义“监督学习标签口径”（真实、可交易）：
  - [x] forward return（当前落地：5d） + 成本惩罚（commission+slippage 近似），形成统一 target（回撤惩罚/多周期可作为后续迭代）。
  - [x] 训练/验证按时间切分，禁止泄露。
- [x] 训练一个可解释的 baseline 模型（优先每个 trader_type 一套）：
  - [x] 输出为“排序分数”，供 TopK 选股。
  - [x] 先上简单模型（线性/树模型）以便解释与快速迭代。
- [x] 与 Layer-1 结合：
  - [x] Layer-1（CandidateGeneration）生成 per-trader 候选池（成本控制）；Layer-2（StockSelector）仅在 request.universe 上打分并输出 scores/diagnostics。

### P2（MoE 仅 shadow：不进生产核心）

- [x] shadow：调度器可选启用 enable_moe_shadow=true，生成独立的 MoE shadow 快照（不影响生产选股）。
- [x] 灰度哈希稳定：按 trace_id 做 crc32 灰度，避免 Python hash 随机化导致不可复现。
- [x] 落盘：runtime_data/stock_selection_moe_shadow_history/（与 candidate_generation_shadow 分离）。

#### 后续（Backlog，不在本轮交付）
- MoE 重构为“融合多个监督模型/风格专家”的层：experts=per-trader/per-signal；gate 学习权重。
- 统一输出 score/rank（而不是逐只股票 buy/no-buy）。
- 人工确认后再逐步 rollout（发布级推进/回退，不做运行时开关回滚）。
## 停止条件（防止扩大改动/脑裂）

- 任何训练/评估链路只要发现“模拟/假数据”，立即停止推进并 fail-fast。
- 若无法从统一落盘数据计算真实 forward return，则暂停 P1/P2，仅保留规则链路。

## 最小验证清单（每个阶段都要能跑）

- P0：能生成“无假数据”的训练样本 manifest；无行情则明确报错。
- P1：能训练并落盘 per-trader 监督模型与 manifest（样本量/丢弃原因/基础指标），并在生产快照中记录 selection_mode/scores。
- P2：MoE 仅 shadow，不影响生产；shadow 与 current 的差异可观测。
