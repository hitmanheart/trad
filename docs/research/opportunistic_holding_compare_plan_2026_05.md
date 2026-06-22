# 文件路径：docs/research/opportunistic_holding_compare_plan_2026_05.md
# 文件名：opportunistic_holding_compare_plan_2026_05.md
# 文件职责：梳理 opportunistic 当前正式持有/止盈链路，与 `docs/archive/fix-celue-1-archive.md` 的历史结论做差异对照，并定义最小 compare 方案。

# opportunistic 正式持有/止盈最小 compare 方案

> 当前状态（2026-06-21）：本文是 2026-05-17 的 research compare 方案和历史差异对照，只作只读追溯。当前 opportunistic 正式链路、持仓/止盈/退出口径和可执行 compare 入口，以 `README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、`docs/architecture/RL_MAINLINE_GUIDE.md`、`docs/howto/evaluation_entrypoints.md` 与实际代码为准；不得把本文当作今天的正式改仓、改订单或恢复旧 trader 类逻辑的入口。

## 结论小结（北京时间 2026-05-17 21:41）

1. 当前 opportunistic 正式持有/止盈主链，不在 `strategies/ai_traders/trader_opportunistic.py` 里。
2. 当前正式链路是：
   - `RL incumbent serving`
   - `TradingPolicy`
   - `ExitPolicy`
   - `order builder`
3. `docs/archive/fix-celue-1-archive.md` 的早期历史结论曾写成：opportunistic 更像 `5-10` 天短打；但这条表述后续已被补充只读统计收紧。
4. 当前正式系统却主要用统一账户层止盈/止损与卖出预算约束管理 opportunistic，天然更偏“统一治理”，不是“机会席位单独快进快出”。
5. 因此第一轮不该直接改 trader 类，也不该同时混改 RL、TradingPolicy、ExitPolicy。最小 compare 应先只动 **TradingPolicy 的 opportunistic 卖出节奏解释层 / 候选层**，验证“哪些票真的适合更快兑现”，而不是先假设“统一短持有更优”。

## 1. 本次要解决什么问题

不是泛泛地问“opportunistic 怎么加强”，而是具体问：

- 当前正式 opportunistic 的持有/止盈是谁决定的；
- 它为什么和 `docs/archive/fix-celue-1-archive.md` 早期“`5-10` 天短打”表述不一致；
- 下一步最小 compare 应该落在哪一层。

## 2. 反脑裂调研结论

### 检索关键词

- `opportunistic`
- `RL incumbent serving`
- `TradingPolicy`
- `take_profit_ladder`
- `stop_loss_policy`
- `ExitPolicy`
- `held_add`
- `signal_action`
- `target_position`
- `held_action_same_direction_assist`

### 关键命中摘要

1. `strategies/ai_traders/trader_opportunistic.py`
   - 文件内已明确写明：当前正式 trader 主脑以 `RL incumbent serving` 为准；
   - 本类 `generate_signals(...)` 只用于历史兼容、局部诊断与测试闭环；
   - 不进入 opportunistic 今日正式生产决策路径。

2. `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`
   - 正式 per-trader signal 由 RL serving 结果映射生成；
   - 其中 `target_position / signal_action / policy_entry_score` 都在这里变成正式候选信号字段。

3. `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_generate.py`
   - default/team 正式链路先 `apply_trading_policy(...)`；
   - 再 `apply_exit_policy_to_signals(...)`；
   - 最后才进订单构建。

4. `zservices/trading/trading_policy_service.py`
   - 当前正式统一止盈规则是 `take_profit_ladder`：
     - `15%` 盈利先卖 `1/3`
     - `30%` 盈利再卖 `1/2`
   - 当前正式统一止损规则是 `stop_loss_policy`：
     - `5% / 8% / 12%` 三档减仓或清仓
   - 这些规则默认不是 opportunistic 专属，而是账户级统一政策。

5. `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_exit_policy.py`
   - ExitPolicy 当前是 `cap-down only`
   - 只能减仓或清仓，不能加仓；
   - 核心作用是基于校准层证据做保守退出，不是 opportunistic 专用快进快出模块。

6. `README.md`
   - 已明确 `trend / opportunistic` 的 held_action_score 样本仍薄；
   - 当前不靠硬改正式主链解决，而是继续 replay 补样本。

## 3. 当前正式 opportunistic 链路

### 3.1 正式生产者

当前 opportunistic 正式信号的真正生产者是：

- `RL incumbent serving`
- 入口文件：
  - `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_rl_serving.py`

人话：

- 现在不是 `OpportunisticTrader.generate_signals()` 在决定今天机会席位怎么卖；
- 真正进正式计划的是 RL serving 生成的 signal。

### 3.2 下游治理层

RL 信号出来后，至少还会过两层：

1. `TradingPolicy`
   - 统一管：
     - `target_cash_ratio`
     - `max_daily_turnover_buy`
     - `max_daily_turnover_sell`
     - `take_profit_ladder`
     - `stop_loss_policy`

2. `ExitPolicy`
   - 统一管：
     - 是否基于校准桶证据减仓或退出
     - 只允许 cap-down

### 3.3 当前正式语义

当前正式 opportunistic 的持有/止盈，更像：

- 先由 RL 给出意图；
- 再被统一账户层纪律做二次收口；
- 最后用 ExitPolicy 做保守减仓。

这套语义不等于：

- opportunistic 独立按统一 `5-10` 天短打；
- opportunistic 独立按更快兑现节奏运行；
- opportunistic 有单独的短持有正式策略。

## 4. 与 fix-celue-1 的关键冲突

`docs/archive/fix-celue-1-archive.md` 的早期历史只读结论曾写成：

- opportunistic 最适合：
  - `hold_5`
  - 或 `hold_10`
- 不适合：
  - 长拿 20 天
  - 幻想每只票都走大主升

但在补完 `candidate_generation` 前段真实生效修正，并对 `v4_guard_heavier front-row top10` 用本地统一行情逐票补齐 `5d / 10d / 20d / 60d` 后，这个表述已经不够准确。

当前更接近事实的结论是：

- baseline 老前排里，确实有一部分票更像 `5-10` 天冲高后衰减；
- 但当前更值得保留研究的 `v4_guard_heavier front-row`，并不支持“统一更早止盈”；
- 一旦 front-row 选对，`20d / 60d` 经常继续优于过早兑现。

而当前正式链路的核心特征却是：

1. `TradingPolicy.take_profit_ladder`
   - 统一按盈利阈值分层卖；
   - 不是按 opportunistic 的短持有天数来卖。

2. `TradingPolicy.stop_loss_policy`
   - 统一按亏损阈值减仓；
   - 不是机会席位独立的快节奏退出。

3. `ExitPolicy`
   - 是风险保守减仓器；
   - 不是 opportunistic 风格化兑现器。

### 4.1 真正的差异是什么

当前差异不是“代码里没有卖出逻辑”。

真正差异是：

- 早期历史分析曾支持“机会席位应更短、更快、更少拖”；
- 正式系统实现的是“先统一账户治理，再让机会席位跟着统一治理走”。

所以问题不在“有没有止盈止损”，而在：

- 止盈止损的语义是不是 opportunistic 该要的语义；
- 以及更关键的一点：
  - opportunistic 该要的语义，也不能再粗暴理解成“统一 `5-10` 天短打”。

## 5. 为什么第一轮不能直接改 trader 类

因为 `strategies/ai_traders/trader_opportunistic.py` 当前不是正式主脑。

如果直接改它：

- 很可能只改到历史兼容或测试路径；
- 不会真正改变 today 的正式机会席位卖出行为；
- 还会制造“看起来改了 opportunistic，实际上正式结果没变”的假进展。

## 6. 为什么第一轮也不该同时改 RL / TradingPolicy / ExitPolicy

因为这会导致 attribution 混乱：

- 改 RL：你不知道是选股/持有意图变了，还是卖出纪律变了；
- 改 TradingPolicy：你不知道是账户层奏效，还是 RL 本来就会这么卖；
- 改 ExitPolicy：你不知道是校准保守减仓生效，还是机会席位快打逻辑更好。

第一轮必须单 lane compare。

## 7. 推荐最小 compare 方案

### 推荐方案（最省心）

只比较 opportunistic 在 `TradingPolicy` 层的卖出节奏候选，不动 RL、不动 ExitPolicy。

第一轮只做一件事：

- 把 opportunistic 已持仓票的“分层止盈/止损”读法，
- 对照成一套“只对少数短爆发画像更快兑现”的候选卖出纪律，
- 只做离线 compare。

### 第一轮只允许比较的抓手

建议只动以下一类抓手中的一个：

1. opportunistic 专属 `take_profit` 节奏候选
   - 例如更早兑现、更少分层拖延

或

2. opportunistic 专属 `max holding horizon` 候选
   - 例如只对“极端爆量、续航弱”的画像，在 `5-10` 天后更积极降仓

当前更推荐先做第 `2` 类。

原因：

- 它最贴近当前收紧后的研究边界；
- 也最容易解释 compare 结果；
- 不会一下子改动太多阈值。

### 当前只读统计支持的最小画像候选

基于 `v4_guard_heavier front-row top10` 的 40 个样本，当前最值得保留的短兑现候选，不是“统一更早止盈”，而是下面这种更窄的画像组合：

1. `amount_ratio_10v10 >= 8.0`
2. 同时 `return_skew_20d < 0.5`

补强版候选还可以再加：

3. `turnover_spike_freq_20d >= 0.35`

当前这两条组合的只读结果大致是：

- 组合 1：
  - 命中 `7` 个样本
  - `short_best_ratio ≈ 85.7%`
  - `10d` 平均明显优于 `20d / 60d`
- 组合 2：
  - 命中 `6` 个样本
  - `short_best_ratio ≈ 83.3%`
  - `10d` 优势更强，但样本更少

继续看“值不值得进 compare”时，当前结论也比较清楚：

- 值得做下一轮单 lane compare；
- 但不值得升级成 opportunistic 整体统一卖出规则。

原因是：

- precision 高：
  - 组合 1 的 `false_positive_ratio ≈ 14.3%`
  - 组合 2 的 `false_positive_ratio ≈ 16.7%`
  - 且都没有出现 `20d/60d` 明显多赚 `15%+` 的大误杀样本
- recall 低：
  - 组合 1 仍漏掉约 `64.7%` 的 short-best 样本
  - 组合 2 仍漏掉约 `70.6%` 的 short-best 样本

所以这组规则更像：

- “一小类 opportunistic 持仓的快兑现候选”

而不是：

- “整个 opportunistic 都该照这个规则卖”

人话：

- 真正更像“该快兑现”的，并不是所有高爆发票；
- 更像是“极端放量，但近 20 日收益结构不够顺、不是平滑主升”的那一小类。

## 8. 最小 compare 设计

### 8.1 compare 目标

验证：

- opportunistic 是否存在一小类“更接近 `5-10` 天兑现”才更优的画像；
- 而不是先假设 opportunistic 整体都优于当前更统一、更拖的账户层卖出节奏。

### 8.2 baseline

baseline 用当前正式链路：

- RL serving
- 当前 `TradingPolicy`
- 当前 `ExitPolicy`

### 8.3 candidate

candidate 只做一条候选：

- opportunistic held position 超过 `5` 或 `10` 个交易日后，
- 若命中“极端爆量 + 非平滑收益结构”的画像，且没有继续显著走强，就更主动 reduce/exit。

注意：

- 仍保持 `cap-down only`
- 不允许候选变成自动加仓
- 不改其他 trader

### 8.4 固定不动项

第一轮 compare 固定不动：

- `stable / trend / explorer`
- RL serving 输出
- ExitPolicy
- PositionSizing
- Team Gate
- 账户现金/买入预算主逻辑

### 8.5 验收指标

至少看：

- total_return
- max_drawdown
- return_drawdown_ratio
- 平均持有天数
- 利润回吐

补充：

- 命中样本数不能小到只剩个案；
- 被规则命中的样本，`10d` 必须稳定优于 `20d / 60d`；
- 误杀成本要单列：
  - 也就是这些被提前卖出的票里，有多少本来在 `20d / 60d` 会继续明显更赚钱。
- 同时要单列漏检成本：
  - 也就是还有多少 short-best 样本根本没被规则抓到。
- sell trade count
- turnover

### 8.6 停止条件

若出现以下任一情况，就不该继续推进正式接线：

- 收益改善主要来自极少数窗口，稳定性不足；
- 换手显著升高，收益却没有明显改善；
- 回撤没降、利润回吐也没改善；
- 实际只是更早乱卖，并未更快兑现高赔率机会。

## 9. 建议落点

第一轮更适合新增：

- research compare 文档
- 或 runtime compare 产物

而不是直接改正式 SSOT。

当前不建议：

- 直接改 `config/system/trading_policy_config.json`
- 直接写回归档总文档 `docs/archive/fix-celue-1-archive.md` 冒充正式规则
- 直接把 opportunistic 改成新的正式卖出语义

### 9.1 当前最推荐的最小落地入口

基于现有仓库结构，当前最推荐复用的不是新 compare 脚本，而是：

- `tools/diagnostics/build_held_action_replay_sandbox.py`
- `zservices/trading/held_action_replay_sandbox_service.py`

原因：

1. 它已经具备最小研究闭环：
   - 隔离 replay
   - 隔离 paper
   - 隔离账户快照
   - 第二轮 replay
   - held formal_candidate 证据输出
2. 它天然落在 sandbox 根：
   - 不覆盖正式 `reports/trader_plans/`
   - 不覆盖正式 `runtime_data/accounting/*`
   - 不写正式 offline_eval latest
3. 它更贴合这轮问题：
   - 当前我们研究的是“拿进来以后怎么卖”
   - 不是“正式主链今天直接该怎么改”

### 9.2 最小 compare 设计稿

当前最小 compare 应明确收敛成下面这套：

1. **入口**
   - 用 `build_held_action_replay_sandbox.py`
   - 容器口径走 `scheduler_iofast`

2. **baseline**
   - 当前 held replay sandbox 默认链路
   - 不加 opportunistic 专属快兑现候选

3. **candidate**
   - 只对 `opportunistic` 生效
   - 只在 held 阶段追加一条研究候选：
     - 若命中 `amount_ratio_10v10 >= 8.0`
     - 且 `return_skew_20d < 0.5`
     - 可选再叠加 `turnover_spike_freq_20d >= 0.35`
     - 且超过 `5` 或 `10` 个交易日后没有继续显著走强
     - 则更主动 `reduce / exit`

4. **固定不动项**
   - `stable / trend / explorer`
   - RL serving 输出
   - ExitPolicy
   - PositionSizing
   - Team Gate
   - 账户现金与买卖预算主逻辑
   - selector / candidate_generation

5. **输出产物**
   - sandbox `round1_plan_root`
   - sandbox `paper_payload_path`
   - sandbox `round2_plan_root`
   - `held_action_formal_candidate_evidence_last.json`
   - compare 摘要卡，至少要能读：
     - headline
     - baseline vs candidate
     - opportunistic 命中样本数
     - 提前兑现收益差
     - 误杀成本
     - 漏检成本

### 9.3 第一轮 compare 的推荐阈值顺序

为避免一上来就把样本打得过窄，推荐按下面顺序做：

1. 先跑候选 A：
   - `amount_ratio_10v10 >= 8.0`
   - `return_skew_20d < 0.5`

2. 若 A 有正价值，再跑候选 B：
   - A
   - 再加 `turnover_spike_freq_20d >= 0.35`

原因：

- A 的 recall 略高一些；
- B 更激进、precision 更强，但漏检更多；
- 先看 A，比较适合做第一轮“是否值得继续研究”的门槛。

## 10. 下一步建议

推荐顺序：

1. 直接复用 `held_action_replay_sandbox` 车道做 opportunistic holding compare
2. 第一轮先只跑候选 A
3. 若 A 价值明确，再补候选 B
4. 第一轮只输出对照证据，不改正式配置

人话：

- 现在先别急着“改机会席位”；
- 先把“这小类票提早卖，到底值不值”做成一轮干净对照。

## 11. 当前已落地的最小 research-only 接线

## 结论小结（北京时间 2026-05-18 15:00）

1. 本文第 `9.*` 提到的最小 compare 入口，已经按 research-only 方式接进现有主车道。
2. 当前不是新建第二套 compare 框架，而是继续复用：
   - `held_action_replay_sandbox`
   - `production_aligned_replay`
   - `RL incumbent serving`
3. 当前已落地的最小能力有 3 件：
   - sandbox 会从 `paper_trading_last.json.result.order_history` 恢复最小 `purchase_lots / buy_date`
   - round2 replay 可注入 research-only `research_experiment_flags`
   - `opportunistic` 的 candidate A 会在 RL row 生成前侧、且仅在 research flag 开启时，对少数 held 样本做更早 `reduce`
4. 当前这条线仍然是 research-only：
   - 不改正式默认请求
   - 不改正式 `reports/trader_plans`
   - 不改正式 `runtime_data/accounting/*`
   - 不改正式 offline_eval latest

### 11.1 已落地的实现点

1. `zservices/trading/held_action_replay_sandbox_service.py`
   - sandbox 账户快照现在会基于 `order_history` 恢复最小 `purchase_lots`
   - `seat_holdings` 会带：
     - `buy_date`
     - `quantity`
     - `cost_price`
   - round2 默认注入：
     - `research_experiment_flags.opportunistic_research_candidate_a = true`

2. `zservices/accounting/seat_ledger_service.py`
   - `seat_ledger` 已支持透传 `purchase_lots`
   - 这样 round2 replay 读 seat ledger 时，不会再把 lot 信息丢掉

3. `zservices/trading/production_aligned_replay_service.py`
   - `_build_plan_inputs_for_snapshot(...)` 已支持 research-only `research_experiment_flags`
   - 仅在调用方显式传入时才带上

4. `zservices/trading/trading_plan_generation_service_modules/trading_plan_generation_service_trader_signals_snapshot.py`
   - 已从 `seat_ledger` 把 `purchase_lots` 继续带到 `owned_symbol_positions`
   - 已把 `research_experiment_flags` 显式传给 RL serving

5. `zservices/training/rl_serving_runtime_observation.py`
   - 若 position row 已带真实 `purchase_lots`，serving env 会优先使用真实 lot
   - 不再只用“sellable 给 5 天前、locked 给当天”的粗略兜底

6. `zservices/training/rl_serving_runtime.py`
   - 新增 research-only 参数：
     - `research_experiment_flags`
   - 当前仅实现：
     - `opportunistic_research_candidate_a`
   - 生效边界：
     - 只对 `opportunistic`
     - 只对 held 且 baseline 原本 `hold` 的样本
     - 只对 `sellable_shares > 0`
     - 命中：
       - `held_days >= 5`
       - `amount_ratio_10v10 >= 8.0`
       - `return_skew_20d < 0.5`
     - 若再满足：
       - `turnover_spike_freq_20d >= 0.35`
       - 会记为 candidate B hit
   - 当前动作：
     - 优先改成更主动 `reduce`
     - 并在 row diagnostics 留痕：
       - `research_experiment_candidate_a_applied`
       - `research_experiment_candidate_a_hit`
       - `research_experiment_candidate_b_hit`
       - `research_experiment_candidate_a_held_days_estimate`

### 11.2 当前验证口径

已通过的 focused 验证：

1. `tests/unit/zservices/test_held_action_replay_sandbox_service.py`
   - sandbox 快照会写出 `purchase_lots / buy_date`
   - round2 replay 会收到 `research_experiment_flags`

2. `tests/unit/zservices/test_production_aligned_replay_service.py -k research_flags`
   - replay 只在显式传入时带 research flag

3. `tests/unit/zservices/accounting/test_seat_ledger_service.py`
   - seat ledger 可继续稳定承接 `purchase_lots`

4. `tests/unit/zservices/test_rl_serving_runtime.py -k opportunistic_research_candidate_a_can_override_hold`
   - baseline 为 `hold`
   - 开启 research flag 后，candidate A 可把样本改成更早 `reduce`

### 11.3 当前边界

1. 还没有直接改正式交易语义
2. 第一轮 baseline vs candidate A sandbox compare 已完成短窗口真实对照，但当前还没有形成“candidate A 有收益优势”的证据
3. 当前只是把：
   - 真实持有 lot
   - research flag
   - opportunistic 候选 A
   这 3 件基础设施接通

### 11.4 下一步

1. 第一轮真实对照结论已经明确：
   - 直接用当前 `held_action_replay_sandbox` 默认入口跑 baseline 是无效的
   - 原因不是 candidate A 无效，而是 sandbox 默认 `round1_replay_mode=rebuild_all_with_current_incumbents` 且不给 `round1` 提供 `account_snapshot_root`
   - 这会导致 `round1` `effective_plan_days=0`，后续 `paper_trading_last` 只是对空计划目录做空回放，得到 `trade_count=0 / portfolio_nonzero_days=0`
2. 当前可用的最小 compare 入口已经确认：
   - `plan_root` 必须直接指向一个真实可成交的历史 per-trader 计划根
   - 第一轮使用：
     - `runtime_data/held_action_replay_sandboxes/held_pilot_20250421_20250430_overcompressed_peak/round2/generated_plans/a6a8f86623587c29`
   - `round1_replay_mode` 使用：
     - `historical_artifacts_only`
   - `paper_trader_type` 必须显式设为：
     - `opportunistic`
3. 第一轮真实结果（窗口：`2025-04-21 -> 2025-04-30`）：
   - baseline：
     - `held_action_count=3`
     - `same_direction_count=0`
     - `formal_candidate_allowed_count=0`
   - candidate A：
     - `held_action_count=3`
     - `same_direction_count=0`
     - `formal_candidate_allowed_count=0`
   - 结论：
     - candidate A 在这轮样本里没有一次触发有效改写
     - 这不是“触发后输钱”，而是“压根没有命中画像”
4. 逐条样本归因（同一只票：`300757.SZ`）：
   - `2025-04-23`
     - baseline 已经是 `reduce / held_reduce`
     - `purchase_lot.buy_date=2025-04-22`
     - `held_days` 明显不足 `>=5`
   - `2025-04-29`
     - baseline 是 `buy / held_add`
     - `purchase_lot.buy_date=2025-04-28`
     - `held_days` 仍不足 `>=5`
   - `2025-04-30`
     - baseline 仍是 `buy / held_add`
     - `purchase_lot.buy_date=2025-04-28`
     - `held_days` 仍不足 `>=5`
   - 所以当前 candidate A 没生效的主因不是 amount/turnover 条件，而是这轮 held 样本都处于过短持有阶段
5. 当前收口判断：
   - candidate A 不应直接推进正式链路
   - 也不应仅凭这轮结果删除
   - 但截至 `2026-05-18`，为避免继续无效长跑，已先补做只读长窗口预估：
     - `smoke_held_opportunistic_archive_20260420_b`（`2025-03-10 -> 2025-05-20`）：
       - `held_action_count=10`
       - `held_days >= 5` 命中数 `0`
       - `held_days >= 3` 命中数也只有 `1`
       - 样本仅分布在 `300548.SZ / 688048.SH / 688205.SH`
     - `smoke_held_opportunistic_archive_20260420`（`2025-06-10 -> 2025-07-04`）：
       - `held_action_count=1`
       - `held_days=1`
     - 合并两个真实 `opportunistic` archive 窗口后，`67` 个交易日内共 `11` 条 held 动作，但 `held_days >= 5` 仍为 `0`
   - 但这里还要加一个关键口径说明：
     - `candidate A` 当前代码并不是对所有 held/exit 样本生效
     - 它只在 `has_position=true` 且 `action_hint == hold` 的样本上评估，目的是把“本来准备继续拿”的票改成更早 `reduce/sell`
     - 因此前述 archive 里的 `held_exit` 样本，只能说明当前真实链路很少把 opportunistic 持仓拖久，不能单独作为 candidate A 方向被全面证伪的证据
   - 同时，再向上追到 `reset_archive` 的更原始 opportunistic seat ledger 后，得到更强的只读结论：
     - `2025-03-11 -> 2026-04-17` 共 `186` 个交易日
     - opportunistic 连续持有 run 最长只有 `3` 天
     - `>=5` 天 run 数仍是 `0`
     - 补充统一口径：
       - 若按当前正式主读口 `local_intended_target_position_before_position_sizing` 看近端 RL-only run，
         上限已进一步收紧到 `2d`；
       - 因而本文件与后续统一契约并不冲突，二者共同结论仍是“真实 run 极短，不支持把它读成统一长持风格”。
   - 再补“真实买后若机械多拿”的只读对照后，也要同步收紧结论：
     - 用 `reset_archive` 的 opportunistic 真实持仓 run，结合本地 `stock_daily` 日线，对每次真实买入做“实际退出 vs 多持到 `5/10/15` 个交易日开盘”的对照
     - 在当前已买到的样本里：
       - `2025` 年样本 `10` 条，`hold_5/10/15` 相对实际退出的平均超额收益约为 `-3.1% / -4.9% / -3.7%`
       - `2026` 年样本 `6` 条，`hold_5/10/15` 相对实际退出的平均超额收益约为 `-6.9% / -6.1% / +4.8%`
     - 这说明“历史最强 opportunistic 股票更适合 `5-10` 天”并不等价于“当前系统已经买到的票应该机械多拿到 `5-10` 天”
     - 当前系统真实买到的票若质量不够，简单延长持有平均并不会更赚钱
   - 再对 `reports__trader_plans` 的已有持仓信号做只读归因，当前更多是：
     - `learning_fields_ready_override` 已直接把 `intended_target_position` 压低
     - 计划自然落成 `held_reduce`
     - 所以当前 `1-3` 天过短持有，更像 RL/持仓续航意图本身偏短，而不是单纯“每天重做计划导致被动换股”
   - 因此当前更准确的收口不是“方向无效”，而是：
     - 当前 `candidate A(held_days>=5)` 阈值与真实样本结构失配
     - 应保留 held compare 基础设施与 research flag
     - 但若继续做这条线，下一步应先重定义更贴近真实样本的画像，而不是直接再开长窗口 compare
     - 且第一修题点不应理解成“直接强行最短持有 `>=5` 天”，而应优先：
       - 提升 opportunistic 选到真爆发/真续航票的概率
       - 再修 RL 对已命中强票的续航意图
6. 推荐下一步：
   - 不直接继续为当前 `candidate A(held_days>=5)` 新开长窗口 compare
   - 若继续这条方向，优先重定义候选口径，例如：
     - 改成更贴近真实样本分布的 `held_days >= 2/3`
     - 或改成“高波动票在第 2/3 天出现量价衰减时更早 reduce”
   - 当前研发优先级仍应切回：
     - `opportunistic` 上游送池补强
     - `trend / opportunistic @ strong / normal` downstream 压缩归因
