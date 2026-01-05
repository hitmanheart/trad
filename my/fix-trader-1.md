# fix-trader-1：按 trader_type 定制候选池与推送（方案设计）

## 结论小结

- 现状确认：当前“按 trader_type 推送不同候选池”的能力 **在 Layer-2（StockSelector.select_stocks(trader_type=...)）有实现线索**，但 Layer-1（CandidateGeneration）仍是“统一排序字段 + TopN”，不符合业务期望。
- 硬约束：Web UI / 调度链路禁止假数据；当数据能力不足时必须明确降级/空态，不允许“看起来像真”的默认值。
- 推荐路径（军师决策）：先做 **最小入侵可恢复版本**（方案A：把 Universe/候选池的“来源与模式”做成 SSOT + 可观测事实，并让 CandidateGeneration 严格尊重输入 universe），再演进到 **长期最优版本**（方案B：候选池按 trader 特点分层治理，可离线评估与版本晋升）。
- 数据口径澄清：完整模式股票池额外过滤字段来自本地落盘 (trad_data/unified/raw/stock/share_capital/*, trad_data/unified/raw/stock/stock_daily/*); 之前因 loader 缺 get_market_cap/get_latest_prices/get_daily_data 接口导致过滤被跳过。
- 依赖顺序：fix-backtest-engine-daily-1（上游成本/回测语义） → fix-trader-1（本文件） → fix-stock-selection-ml-1（下游监督模型）。

## 背景与业务目标

- 业务目标：不同 trader（如 stable/trend/opportunistic/explorer）应收到符合其“风格/持仓周期/波动容忍度/信号类型”的候选池，而不是同一批 TopN。
- 关键动机：
  - 提升选股质量（更贴近交易员策略分工）。
  - 降低误导：杜绝“同一候选池换个名字分发”的伪差异。

## Anti-Split 调研命中（关键证据）

- 选股官实现线索：
  - strategies/stock_selector_moe.py：StockSelector.select_stocks(market_data, trader_type=...)（存在按 trader_type 分流入口）。
  - zservices/jobs/data_update_scheduler/scheduler_stock_selection.py：调度器会构造 StockSelector 并对每个 trader_type 分别调用（Layer-2）。
- CandidateGeneration 现状：
  - zservices/trading/candidate_generation_service.py：score_field 默认 amount（缺列回退 float_mv，否则 symbol 排序），对每个 trader 仅做 TopN 截断。
  - share/contracts/candidate_generation_contracts.py：契约含 universe_symbols / max_candidates_by_trader / candidate_symbols_by_trader。

## 现状问题（为什么你感觉“能力消失/不符合业务”）

- 当前 Layer-1（CandidateGeneration）没有 trader-aware 的“特征/规则/模型”差异，只做 TopN；因此你看到“每个 trader 一样”是符合当前实现的。
- 当前 Layer-2（StockSelector）虽然有 trader_type 入参，但它是在候选池之后才做最终选择；若输入候选池本身不分流，整体效果仍会被拉平。

## Contract-First（契约优先）

### 需要固化的事实（SSOT）

- 1）Universe 来源事实：
  - universe_source: stock_pool_full / stock_pool_lightweight / …
  - universe_count
  - universe_lightweight_mode（已移除）
- 2）CandidateGeneration 事实：
  - candidate_generation_version_id
  - candidate_universe_by_trader（每个 trader 的候选集合）
  - diagnostics（必须包含：使用的规则/字段/阈值/是否降级）

### 输入输出对齐（I/O）

- 输入：
  - universe_symbols（必须被 CandidateGeneration 真正使用，而不是仅落盘不参与过滤）
  - trader_types
  - max_candidates_by_trader
- 输出：
  - candidate_symbols_by_trader（每个 trader 的候选池）
  - candidate_scores_by_trader（可选，但建议用于解释/回放/评估）

## 方案对比

### 方案A：最小入侵（推荐先落地）

- 核心思路：
  - 不引入新模型/新数据依赖；先把现有链路“对齐且可观测”。
- 关键改动点：
  - CandidateGeneration 必须严格尊重 request.universe_symbols（先做交集过滤，再排序+TopN）。
  - 在调度落盘里记录：每个 trader 的候选池来源、候选池大小、以及是否发生降级。
- 收益：
  - 立刻消除“看起来对了但其实没用”的不透明状态。
  - 为后续 trader-aware 候选池做 SSOT 与回放基础。
- 风险：
  - 仍然不能保证“每个 trader 候选池明显不同”（因为规则还没变）。

### 方案B：长期最优（按 trader 特点定制候选池）

- 核心思路：引入 TraderUniversePolicy（按 trader_type 的候选生成策略），并纳入 CandidateGeneration 的版本治理体系。
- 可能策略方向（必须基于真实数据能力）：
  - stable：偏大市值/低波动/稳定基本面
  - trend：偏动量/趋势强
  - opportunistic：偏高流动性/高波动/事件驱动
  - explorer：更宽松探索（但要有风险约束）
- 收益：
  - 候选池分工清晰，真正服务“炒股赚钱”的业务。
- 风险：
  - 依赖数据字段与指标计算；需要补齐数据能力与评估闭环，否则容易变成“拍脑袋规则”。

## 工作项（P0–P2）

- P0（本周可完成，恢复正确语义与可观测性）
  - [x] CandidateGeneration：对 stock_pool 先按 request.universe_symbols 做过滤（严格输入对齐）。
  - [x] 调度落盘：记录 universe_source/universe_count/universe_lightweight_mode（已移除），并在 CandidateGeneration diagnostics 里记录降级原因。
    - [x] 完整模式股票池：补齐 loader 接口（市值/最新价/日线成交额），确保完整模式不再等于轻量（已对齐 DataLoader.get_market_cap/get_latest_prices 的委托）。
- P1（能力恢复：trader-aware 候选池）
  - [x] 定义 TraderUniversePolicy（接口+默认实现），为不同 trader_type 提供不同候选生成规则。
  - [x] CandidateGenerationConfigRegistry 扩展：支持 per-trader 策略参数（字段/阈值/权重）。
- P2（治理与评估）
  - [x] 为每个 trader_type 建立离线评估指标（forward return：avg_return/hit_rate/p50/p90 + eval/drop 计数），并落盘为 SSOT；本轮仅 dry-run，不自动晋升。
  - 说明：你明确倾向“先够用、别把 readiness gate 做复杂”，因此本轮按方案A先不落地晋升门禁；后续改为“每周一次离线生成评估报表”再决定是否引入晋升治理。
