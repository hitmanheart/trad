# 文件路径：docs/howto/trading_plan_config_quick_card.md
# 文件名：trading_plan_config_quick_card.md
# 文件职责：提供交易计划配置变更的 1 屏速查卡，供新人、新窗口 AI、快速开发前先过一遍。

# 交易计划配置速查卡

## 结论小结

- 目标：把“交易计划参数该放哪、先做什么、绝对别做什么”压缩成 1 屏就能看完的速查卡。
- 为什么要做：以后加参数如果先动代码再想归属，最容易把正式主链、研究任务、测试口径做散，最后影响你判断策略到底能不能更赚钱。
- 做完如何判断有没有用：以后新加一个交易计划参数时，只要先对照这张卡片，就能在 1 分钟内判断它该不该进 SSOT、该不该进 UI、该不该进 `TradingPlanGenerationConfig`。

## 1）先问自己 5 句

- **会影响赚钱主链吗**
  - 人话：会不会改变今天买多少、卖多少、看多少票、用哪份证据？
- **需要反复人工调吗**
  - 人话：这是业务参数，还是开发/研究内部旋钮？
- **已有正式来源吗**
  - 人话：是不是别的 SSOT 已经有了，不该再复制一份？
- **属于别的模块吗**
  - 人话：是不是其实归 `position_sizing / exit_policy / rebalance_scheduler`？
- **会不会把 RL 职责又塞回来**
  - 人话：这个参数是不是其实属于 `stock_selection_quality / Bayes-Kelly / Team Gate / RL 职责收口`，不该顺手塞进 `trading_plan_generation` 总表？
- **放出来会更乱吗**
  - 人话：开放成配置或 UI 开关后，会不会让对照结论更难解释？

## 2）按答案落位

- **进 `A 类 / config/config.json::trading_plan_generation.*`**
  - 条件：直接影响正式计划生成，而且需要稳定调优
- **留 `B2 类 / 代码默认`**
  - 条件：算法门槛、平滑参数、证据质量底线
- **留 `C 类 / 走别处`**
  - 条件：运行时路径、成本口径、测试兜底值，或已有其他正式来源
- **不进本类**
  - 条件：本来就属于相邻模块契约

## 3）固定顺序

- **先看职责边界**
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
- **先改文档**
  - `docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md`
- **再改配置或 builder**
  - 进 SSOT 才改 `config/config.json` + builder
- **再查正式消费者**
  - `rg -n "TradingPlanGenerationConfig\(" zservices -S`
- **最后 Docker 验证**
  - 禁止拿宿主机结果冒充正式结论

## 4）绝对不要

- **不要先加字段后补文档**
- **不要把 B2/C 类直接开放到 UI**
- **不要复制已有正式来源**
- **不要把别的模块参数顺手塞进交易计划总表**

## 5）一眼记住

- **先看总规则**
  - `docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md`
- **再看职责边界**
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - 人话：先确认这事到底该不该归交易计划层，再决定要不要加参数
- **再看完整清单**
  - `docs/howto/trading_plan_config_change_checklist.md`
- **再动手**
  - 人话：先想清楚放哪，再动代码，最不容易把赚钱主链改歪。
