# 文件路径：docs/research/opportunistic_holding_compare_plan_2026_05.md
# 文件名：opportunistic_holding_compare_plan_2026_05.md
# 文件职责：梳理 opportunistic 当前正式持有/止盈链路，与 fix-celue-1 的历史结论做差异对照，并定义最小 compare 方案。

# opportunistic 正式持有/止盈最小 compare 方案

## 结论小结（北京时间 2026-05-17 21:41）

1. 当前 opportunistic 正式持有/止盈主链，不在 `strategies/ai_traders/trader_opportunistic.py` 里。
2. 当前正式链路是：
   - `RL incumbent serving`
   - `TradingPolicy`
   - `ExitPolicy`
   - `order builder`
3. `fix-celue-1.md` 的历史结论是：opportunistic 更像 `5-10` 天短打。
4. 当前正式系统却主要用统一账户层止盈/止损与卖出预算约束管理 opportunistic，天然更偏“统一治理”，不是“机会席位单独快进快出”。
5. 因此第一轮不该直接改 trader 类，也不该同时混改 RL、TradingPolicy、ExitPolicy。最小 compare 应先只动 **TradingPolicy 的 opportunistic 卖出节奏解释层 / 候选层**，验证“短持有是否真的更优”。

## 1. 本次要解决什么问题

不是泛泛地问“opportunistic 怎么加强”，而是具体问：

- 当前正式 opportunistic 的持有/止盈是谁决定的；
- 它为什么和 `fix-celue-1.md` 的 `5-10` 天结论不一致；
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

- opportunistic 独立按 `5-10` 天短打；
- opportunistic 独立按更快兑现节奏运行；
- opportunistic 有单独的短持有正式策略。

## 4. 与 fix-celue-1 的关键冲突

`fix-celue-1.md` 的历史只读结论是：

- opportunistic 最适合：
  - `hold_5`
  - 或 `hold_10`
- 不适合：
  - 长拿 20 天
  - 幻想每只票都走大主升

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

- 历史分析支持的是“机会席位应更短、更快、更少拖”；
- 正式系统实现的是“先统一账户治理，再让机会席位跟着统一治理走”。

所以问题不在“有没有止盈止损”，而在：

- 止盈止损的语义是不是 opportunistic 该要的语义。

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
- 对照成一套 `5-10` 天快节奏候选卖出纪律，
- 只做离线 compare。

### 第一轮只允许比较的抓手

建议只动以下一类抓手中的一个：

1. opportunistic 专属 `take_profit` 节奏候选
   - 例如更早兑现、更少分层拖延

或

2. opportunistic 专属 `max holding horizon` 候选
   - 例如 `5-10` 天到期后更积极降仓

当前更推荐先做第 `2` 类。

原因：

- 它最贴近 `fix-celue-1.md` 的历史结论；
- 也最容易解释 compare 结果；
- 不会一下子改动太多阈值。

## 8. 最小 compare 设计

### 8.1 compare 目标

验证：

- opportunistic 如果更接近 `5-10` 天兑现，
- 是否优于当前更统一、更拖的账户层卖出节奏。

### 8.2 baseline

baseline 用当前正式链路：

- RL serving
- 当前 `TradingPolicy`
- 当前 `ExitPolicy`

### 8.3 candidate

candidate 只做一条候选：

- opportunistic held position 超过 `5` 或 `10` 个交易日后，
- 若没有继续显著走强，就更主动 reduce/exit。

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
- 直接写回 `fix-celue-1.md` 为正式规则
- 直接把 opportunistic 改成新的正式卖出语义

## 10. 下一步建议

推荐顺序：

1. 先定位当前 offline compare / tuning 能否只覆盖 opportunistic
2. 若已有现成 compare 服务，优先复用
3. 若没有，再补一个最小 opportunistic-only compare 方案
4. 第一轮只输出对照证据，不改正式配置

人话：

- 现在先别急着“改机会席位”；
- 先把“机会席位是不是该 5-10 天更积极兑现”这件事，做成一轮干净对照。

