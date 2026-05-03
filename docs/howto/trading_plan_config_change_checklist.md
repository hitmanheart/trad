# 文件路径：docs/howto/trading_plan_config_change_checklist.md
# 文件名：trading_plan_config_change_checklist.md
# 文件职责：提供“新增或修改交易计划配置参数”前的最小检查清单，避免参数继续散落、误进 UI、误进 SSOT。

# 交易计划配置变更检查清单

## 结论小结

- 目标：给以后新增或修改 `TradingPlanGenerationConfig` / `trading_plan_generation.*` 参数时，一个 5 分钟就能走完的固定检查单。
- 为什么要做：如果参数一着急就直接塞进 dataclass、`config/config.json` 或 UI，最容易造成“正式口径一套、研究任务一套、测试又一套”，最后影响你判断哪种策略真的更赚钱。
- 做完如何判断有没有用：每次加新参数前，只要先过这张清单，就能更早发现“这个参数其实不该进这里”“这个参数会不会把离线对照口径弄乱”。

## 1）先判断：这次到底要改什么

- **场景 A：新增字段**
  - 例子：准备给 `TradingPlanGenerationConfig` 再加一个新阈值/新开关/新路径
- **场景 B：已有字段改默认值**
  - 例子：把 `max_orders_per_trader` 从 `3` 改成 `4`
- **场景 C：已有字段改归属**
  - 例子：把某个代码默认值改成 SSOT，或把某个参数准备开放给 UI

## 2）先答 5 个问题

- **问题 1：它会直接影响赚钱主链吗**
  - 人话：它会不会改变“今天买多少、卖多少、看多少只票、用哪份证据”？
- **问题 2：它需要被反复人工调吗**
  - 人话：这是日常业务参数，还是开发/研究时才偶尔动一下的内部旋钮？
- **问题 3：它是不是已有正式来源**
  - 人话：这个值是不是已经在别的 SSOT 里有正式配置，不该再复制一份？
- **问题 4：它是不是其实属于别的模块**
  - 人话：它是不是更应该放到 `position_sizing / exit_policy / rebalance_scheduler / trade_executability`？
- **问题 4.1：它会不会把已拆出去的 RL 职责又塞回来**
  - 人话：它是不是其实更属于 `stock_selection_quality / Bayes-Kelly / Team Gate / RL 职责收口`，不该顺手进 `TradingPlanGenerationConfig`？
- **问题 5：放出来会不会让对照更乱**
  - 人话：如果把它开放成配置或 UI 开关，会不会让回测/对照结论更难解释？

## 3）按答案落位

- **进 `A 类 / config/config.json::trading_plan_generation.*`**
  - 条件：直接影响正式计划生成结果，而且确实需要稳定调优
  - 常见例子：仓位上限、总暴露、候选评估上限、offline-eval 主窗口
- **留 `B2 类 / 代码默认`**
  - 条件：更像算法门槛、平滑参数、证据质量底线
  - 常见例子：`offline_eval_min_*`、`offline_eval_weight_*`
- **留 `C 类 / 走别处`**
  - 条件：它是运行时路径、成本口径、测试兜底值，或已有其他正式来源
  - 常见例子：`offline_eval_report_path`、`commission`、`slippage`
- **不进 `TradingPlanGenerationConfig`**
  - 条件：它本来就属于相邻模块契约
  - 常见例子：`position_sizing.*`、`exit_policy.*`、`rebalance_scheduler.*`

## 4）最小执行顺序（强建议）

- **第 0 步：先看职责边界**
  - 先看：`docs/architecture/RL_MAINLINE_GUIDE.md`
  - 再看：`docs/architecture/PROJECT_CONTRACTS.md`
- **第 1 步：先改文档**
  - 先更新：`docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md`
  - 如果是正式契约，再同步：`docs/architecture/PROJECT_CONTRACTS.md`
- **第 2 步：再改配置或 builder**
  - 若进 SSOT：改 `config/config.json` + `_try_build_trading_plan_generation_config_from_ssot()`
  - 若不进 SSOT：只改代码默认值或显式实验覆写点
- **第 3 步：再查正式消费者**
  - 看正式路径有没有还在裸 `TradingPlanGenerationConfig()`
  - 关键检索命令：`rg -n "TradingPlanGenerationConfig\(" zservices -S`
- **第 4 步：最后跑 Docker 验证**
  - 禁止拿宿主机直跑结果当正式结论

## 5）绝对不要做的事

- **不要先加字段后补文档**
  - 人话：先改代码、文档以后补，几乎一定会留下第二套口径
- **不要把 B2/C 类字段直接开放到 UI**
  - 人话：算法旋钮、路径参数、成本口径，不该直接给页面当控制台按钮
- **不要复制已有正式来源**
  - 人话：例如 `commission / slippage` 已有 `config.backtest`，不要再在 `trading_plan_generation.*` 复制一份
- **不要顺手跨模块扩散**
  - 人话：一个参数如果属于 `exit_policy`，就别为了省事塞到交易计划总表里

## 6）改完后的最小验收

- **验收 1：文档已更新**
  - `TRADING_PLAN_CONFIG_GOVERNANCE.md` 已说明这个参数属于哪一类
- **验收 2：正式来源只有一处**
  - 人话：能明确回答“这个参数最终以哪里为准”
- **验收 3：正式路径没有偷吃旧默认**
  - 若进 SSOT，正式消费者应改成统一走 builder
- **验收 4：Docker 验证通过**
  - 至少覆盖：builder 读取测试 + 一条正式主链或正式调度路径测试

## 7）推荐用法（最省心）

- **先看职责边界**
  - `docs/architecture/RL_MAINLINE_GUIDE.md`
  - 人话：先确认这是不是交易计划层该管的事，再决定要不要加参数
- **加字段前先看**
  - `docs/architecture/TRADING_PLAN_CONFIG_GOVERNANCE.md`
- **赶时间先看 1 屏版**
  - `docs/howto/trading_plan_config_quick_card.md`
- **动手前过一遍这张清单**
  - `docs/howto/trading_plan_config_change_checklist.md`
- **改完再做 Docker 验证**
  - 人话：先想清楚放哪，再动手改，最后用容器验收，最不容易把赚钱主链改歪。
