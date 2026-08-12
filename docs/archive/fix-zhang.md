# 文件路径：fix-zhang.md
# 文件名：fix-zhang.md
# 文件职责：正式模拟账户简化实施方案，约束账户事实、消费者迁移、失败语义、验证和旧资产安全退役。

# 正式模拟账户简化实施方案

> 状态：已完成（2026-08-12；以代码、测试和 Docker 验收证据为准）。
> 建立日期：2026-08-12。
> 现行契约：实施期间仍以 `DESIGN.md`、`AGENTS.md`、README 和
> `docs/architecture/PROJECT_CONTRACTS.md` 为准；若本方案与其冲突，先暂停并修订契约。
> 说明：本文是一次性实施清单，不是第二份长期契约。完成后仅保留结果摘要并移入
> `docs/archive/`；长期规则只保留在 README、PROJECT_CONTRACTS 和对应 how-to。

> 回滚：本次实施前已执行并验证
> `python tools/create_backup_v2.py --mode code --auto --include-key-models`。
> 备份文件为 `backups/trad_code_20260812_161627.zip`，未来如需回滚以该代码备份为来源，
> 不在本方案内增加另一套回滚脚本或长期回滚流程。

## 0. 实施前提

- 当前正式账户保持 `trading_reset_20260812_143540`：现金 200,000、空仓、四席各 50,000、0 个账户事件；
- 实施期间不得再次重置账户，不得改写正式 `account_events.jsonl`；
- 代码回滚只使用已验证备份 `backups/trad_code_20260812_161627.zip`，不新增回滚脚本或流程；
- 正式验收必须使用隔离样本，不得用正式账户试跑成交场景。

## 1. 业务目标

本次目标不是新增一套 `AccountState` 系统，而是把现有结构收缩为一本可验证的电子账：

```text
account_epoch.json
  + account_events.jsonl
  + 明确的当日估值价格
  -> 唯一账户 reducer
  -> account_snapshot_last.json / account_snapshot_history
```

完成后必须达到：

1. 交易计划页面准确显示当前现金、股票、股数、成本、市值、总资产和可卖数量；
2. 计划生成、席位预算、风控和页面消费同一份账户视图；
3. 正式、研究、回测、RL 可复用同一 reducer，但输入与输出目录严格隔离；
4. 缺数据、非法事件、日期断档或身份冲突时明确告警并 fail-closed；
5. 删除不再使用的独立席位账本、重建服务、reset seed 和相关生成物；
6. 最终模块更少、落盘文件更少、来源更少，不以新增脚本或中间层换取表面统一。

## 2. 第一性原理边界

### 2.1 唯一耐久事实

正式账户只允许以下耐久事实：

- `runtime_data/accounting/account_epoch.json`
  - `epoch_id`、`reset_at`、`initial_capital`、reset request 身份；
- `runtime_data/accounting/account_events.jsonl`
  - `deposit`、`withdraw`、`fill`、`execution_receipt`；
- 正式行情数据
  - 只用于指定日期估值，不决定现金、持股数量、成本或席位归属。

任何 snapshot、seat view、页面 readout、预算报告、paper 报告都不是账户事实，不得反向
修补 epoch 或 events。

### 2.2 唯一账户计算

保留 `zservices/accounting/account_snapshot_service.py` 作为账户核心，不新增
`account_state_service.py` 或第二个 reducer。该文件最终只承担：

1. 严格读取 epoch 与 events；
2. 按业务时间和账本追加顺序重放事件；
3. 计算总账户、四席、持仓 lots 和 T+1 可卖数量；
4. 读取指定日期唯一允许的估值价格；
5. 返回并落盘统一 snapshot。

正式运行、健康检查、历史重建、隔离研究必须调用同一 reducer，禁止复制一套现金或持仓
算法。

### 2.3 统一账户视图

不新增 `account_state_last.json`。复用现有：

- `runtime_data/accounting/account_snapshot_last.json`；
- `runtime_data/accounting/account_snapshot_history/<date>_account_snapshot.json`。

统一 snapshot 至少包含：

```text
schema_version
epoch_id
as_of_date
timezone
status / reasons
cash
current_portfolio_value
holding_market_value
positions.{symbol}:
  shares / sellable_shares / locked_shares_today
  avg_cost / market_price / market_value
  lots[]: owner_trader / seat_id / quantity / cost_price / buy_date
seats.{seat_id}:
  cash
  positions.{symbol}: shares / sellable / locked / avg_cost / lots
source_event_count / source_events_sha256
valuation_source / valuation_as_of_date
seat_position_ordering_semantics
```

总账户字段必须由 `seats` 和 lots 聚合而来，不能另算一套再尝试对账。
`seats.<seat>.positions` 必须继续遵守
`earliest_open_lot_date_then_symbol_v1`：按仍存续 lot 的最早 `buy_date` 排序，同日按 symbol，
无有效日期排在最后并按 symbol。该语义必须继续进入 production-aligned replay
request/fingerprint，不得依赖 dict 的偶然插入顺序。

`reserved_cash`、`deployable_cash` 和 approved buying power 属于预算/风控决策，不是账户事实，
只能由统一 snapshot 在预算服务中派生，不得写回账户 reducer。新 epoch 只允许四个正式席位，
`legacy_unassigned` 仅可留在旧 archive 读取兼容中，不进入新 snapshot schema。

账户核心只记录可由现有数据证明的日频权益：`day_start_portfolio_value` 取上一交易日收盘估值，
`peak_portfolio_value` 取当前 epoch 内截至当日的每日收盘估值最大值。没有真实盘中价格序列时，
`intraday_peak_portfolio_value` 必须为不可用并标记来源，禁止用收盘价或旧 snapshot 伪造盘中峰值；
依赖盘中峰值的风险规则按既有 RFC 明确显示缺数据，不启用对应硬线。

### 2.4 必须保留的业务复杂度

- 四个正式 Trader：`stable/trend/opportunistic/explorer`；
- A 股 T+1 lot 与可卖数量；
- 出入金、费用、买卖和成本；
- 同一执行槽幂等、计划 hash 冲突阻断；
- 正式与研究/回测/RL 的路径隔离；
- 历史可重放和 reset archive。

这些是业务要求，不得为了减少代码删除。

## 3. 禁止 fallback 的失败语义

### 3.1 总原则

一个字段只能有一个权威来源。来源缺失时不得换用另一份报告、旧派生物、默认值或猜测值。
必须返回明确错误码、保留上一份已验证 current，并阻断依赖该字段的新计划。

### 3.2 明确禁止

- 禁止从 `paper_trading_last.json` 初始化或恢复正式账户；
- 禁止从 `seat_ledger_last.json` 反向恢复 snapshot；
- 禁止 cash-only snapshot 修补缺失席位信息；
- 禁止从 latest snapshot 修补已有新事件但重放失败的目标日；
- 禁止缺账户时使用默认 10 万/20 万或默认空仓；
- 禁止缺 owner 时猜席位；
- 禁止席位现金为负时自动从其他席位调拨；
- 禁止指定席位卖出不足时消耗其他席位持仓；
- 禁止 reducer 只依赖上游撮合验证 T+1；每笔卖出事件必须再次校验并只消费指定席位中
  `buy_date < sell_event_date` 的可卖 lots；
- 禁止研究目录缺账户时读取正式账户补齐；
- 禁止行情缺失时使用 paper/report 中的价格伪装正式估值。
- 禁止捕获 seat/position 派生异常后继续落盘 `status=ok` 的 snapshot。

### 3.3 不属于 fallback 的确定性规则

以下是账户语义，不是降级：

- 无新事件的下一交易日，使用 epoch + 截至该日的全部 events 重放，数量和现金自然不变；
- 非交易日不执行订单；
- reset 日以 epoch.initial_capital 直接得到空仓账户和四席等额现金；
- 当日估值价格固定使用契约指定的正式 close 数据；当日 close 未就绪时状态为
  `valuation_not_ready`，不得生成依赖当日总资产的新正式计划。

“无新事件时重新重放得到相同状态”取代读取旧 snapshot 的 carry-forward 分支。旧 snapshot 只能
用于 no-write 对比和审计，不能成为新 snapshot 的输入。

### 3.4 告警要求

错误必须至少包含：错误码、目标日期、epoch、输入路径、缺失/冲突字段和建议动作。关键错误：

- `account_epoch_missing_or_invalid`；
- `account_event_invalid`；
- `account_event_time_invalid`；
- `account_execution_slot_missing`；
- `account_execution_plan_hash_conflict`；
- `account_seat_cash_negative`；
- `account_seat_oversell`；
- `account_valuation_not_ready`；
- `account_snapshot_replay_mismatch`；
- `research_account_root_missing`；
- `research_account_root_not_isolated`。

告警只解释事实，不自动修复账本，不自动切换来源。

事件允许晚录入：reducer 按规范化业务时间稳定排序，同一时间按 JSONL 行顺序处理。因此不得仅因
append 顺序与 event_time 不同而报错；只有时间缺失、格式非法、时区无法归一或事件落在 epoch
之前等契约错误才阻断。

## 4. 实施范围与影响面

### 4.1 实施输入与验收对象

实施只以当前代码、正式契约、生产/研究消费者检索、Docker 测试和 runtime 只读状态为依据。

### 4.2 当前生产者

- `formal_daily_execution_service.py`：产生正式 fill 与 execution receipt；
- `scheduler_trading_account_cash_event.py`：产生 deposit/withdraw；
- `trading_account_reset_service.py`：产生 epoch 并归档旧账户；
- `AccountSnapshotService`：产生唯一 account snapshot（内嵌 seats）；
- paper/offline evaluation：只应产生研究/监控报告。

### 4.3 已确认正式消费者

- `zui/pages/trading_plan_page.py`；
- `zui/pages/trading_plan_page_modules/trading_plan_page_workflow_readouts.py`；
- `scheduler_trader_plan_export.py`；
- `trading_plan_generation_service_*`；
- `team_seat_budget_snapshot_service.py`；
- `team_account_exposure_service.py`；
- `distribution_risk_fact_service.py`；
- `context_hub_manifest_service.py`；
- `accounting_health_check.py`。

上述消费者统一改为只接受内嵌 `snapshot.seats`，不得同时尝试 inline 与旧 path。

### 4.4 研究、回放和 RL 消费者

- `production_aligned_replay_service.py`；
- `production_aligned_replay_account_timeline.py`；
- `held_action_replay_sandbox_service.py`；
- `phase0/max_position_size/position_sizing_mode` compare；
- `team_gate_long_window_compare_service.py`；
- `rl_training_runtime_eval_flow_helpers.py`；
- 多个 diagnostics 和 research 工具。

可写研究账户与只读正式 compare 必须分开治理：会生成或推进账户状态的 replay、sandbox、
RL sidecar 必须显式提供隔离 root，并对解析后的真实路径做 containment 检查；明确声明只读的
formal compare 可读取正式 snapshot，但禁止调用任何会落盘的 build 接口。现有
`phase0/max_position_size/position_sizing_mode` compare 缺 root 时可能实例化默认 snapshot service，
这是需修复的正式写入风险，不得保留。

这些消费者统一迁移到内嵌 seats 的 `account_snapshot_history`；确认无消费者后再删除 current 旧产物。

### 4.5 页面实际需要

交易计划页当前直接读取 `account_snapshot_last.json`，需要：

- `as_of_date/status`；
- `cash/current_portfolio_value`；
- `positions` 中的 shares、avg_cost、sellable_shares 和 owner。

页面不需要独立 seat ledger 文件。独立 seat ledger 主要由计划生成和预算消费者读取，可迁移到
snapshot 内的 `seats`。

页面还有一个独立问题：`trading_plan_page.py` 当前把最新选股快照文件日期显示为“计划日”，
再与账户 snapshot 日期比较。两者不同不必然表示账户错误。目标页面必须分别显示并明确命名
“选股数据日/正式计划日/账户状态日”；只有业务契约要求相等时才报警。

### 4.6 本次操作分类

这是高风险跨模块迁移：修改正式资金、仓位、latest/history schema 和正式消费者。必须契约先行、
分阶段、每阶段 Docker 验证，任何阶段不得同时存在两个可写正式账户 producer。

### 4.7 每阶段完成定义

任何阶段只有同时满足以下条件才可标记完成：

1. 代码行为已实现，不是仅更新方案；
2. `PROJECT_CONTRACTS.md` 与 README/对应 how-to 已同步现行口径；
3. 单元、集成或 e2e 测试按影响面同步，且 Docker/app 通过；
4. 新旧生产者/消费者检索结果已更新；
5. 本阶段已无消费者的代码、测试、提示和 current 生成物已按删除门槛退役；
6. `fix-zhang.md` 的完成状态和证据摘要已更新；
7. 未触碰正式 events、reset archive、RL/model 受保护资产。

不得出现“代码已切换但旧契约仍有效”或“文档宣称删除但调度仍会再生成”的半完成状态。

## 5. 目标模块设计

### 5.1 `AccountLedger`

仅负责：

- 严格 event schema；
- 非有限数、身份、日期和来源校验；
- append-only、跨进程锁、批量原子写和幂等；
- 读取原始事件。

不计算现金、持仓、市值或席位预算。

### 5.2 `AccountSnapshotService`

保留现有类名和 DI 入口，避免消费者大规模改名。内部收缩为：

- `reduce(epoch, events, as_of_date) -> AccountState`：纯函数，不读写文件、不取行情；
- `value(state, prices, valuation_date) -> AccountSnapshot`：纯估值；
- `build(as_of_date, roots) -> AccountSnapshot`：唯一编排；
- `persist(snapshot)`：原子写 last/history；
- `to_account_config(snapshot)`：内存适配，不额外落盘。

禁止保留多条 `_try_build_snapshot_from_*`、`repair_*` 和隐式 carry-forward 分支。

### 5.3 正式执行

`formal_daily_execution_service.py`：

- 读取前一计划日统一 snapshot；
- 校验 final 和订单；
- 调用纯撮合函数；
- 原子写 fills + receipt；
- 调用唯一 reducer 生成执行日 snapshot；
- 不读取 paper、seat ledger 或预算报告作为账户起点。

### 5.4 页面与计划生成

- 页面只读统一 snapshot；
- 计划导出只把统一 snapshot 适配成 account_config；
- 计划生成直接读取 snapshot 内嵌 `seats`，不再按路径二次读取 seat ledger；
- `team_seat_budget` 只根据账户事实计算决策预算，不成为账户现金来源。

### 5.5 研究、回测、RL

- 复用相同 reducer 和 snapshot schema；
- 显式注入隔离 epoch/events/output root；
- 不允许默认正式 root；研究调用缺 root 直接失败；
- 历史回放结果仍可产出 `account_snapshot_history`，因此 RL 输入能力不下降；
- 不修改 reward、observation、action、模型版本、registry、latest 或 serving 接线；
- 如 snapshot schema 改变影响模型输入，必须保留字段语义并执行模型输入契约回归，不得静默改维度。

## 6. 分阶段实施步骤与完成情况

### 阶段 0：冻结与基线（完成）

- [x] 用当前页面和底层 JSON 复现一次原始“对不上”症状，逐字段记录选股数据日、formal plan 日、
  account snapshot 日、现金、持仓、席位，区分页面表达问题与账户事实问题；
- [x] 更新 `PROJECT_CONTRACTS.md`，明确修订 snapshot carry-forward、独立 seat ledger 旁路 SSOT、
  reset paper seed、legacy owner 兼容、研究 `AccountSnapshotService -> SeatLedgerService` 链和席位
  排序语义；不得只追加新条款而保留相反旧口径；
- [x] 同步 README 的正式账户总览，明确独立 seat ledger 已退役；
- [x] 生成 no-write 消费者清单，逐项标记正式/研究/历史；
- [x] 重新统计实际文件路径、模块行数与引用数，不沿用评审或本文的快照数字；
- [x] 保存当前新 epoch 的只读健康报告和关键字段摘要；
- [x] 禁止实施期间新增账户字段、fallback 或第二个 reducer。

阶段 0 证据摘要：Docker/app 现有 health 为 `status=ok`，现金/总资产均为 200,000，空仓，
四席各 50,000，0 事件；账户日为 2026-08-12，最新选股数据日为 2026-08-11，reset 后尚无
正式计划目录。当前 snapshot 虽数值正确，但其 evidence 仍声明来源为 `paper_trading_last.json`，
因此属于来源设计错误而非当前资金数值漂移。消费者审计确认约 27 个生产/工具 Python 文件和
28 个测试文件含 seat ledger 语义；迁移按逐组唯一读取源执行。

验收：原始页面症状已分类；消费者、生产者、数据路径和契约冲突全部可回答；
`PROJECT_CONTRACTS.md` 与 README 不再把目标退役项描述为长期 SSOT。

### 阶段 1：统一 reducer 与 schema（已完成）

- [x] 在 `account_snapshot_service.py` 内收窄账户边界；
- [x] 实现现金、持仓、成本、lots、T+1 和四席的唯一重放；
- [x] reducer 自身按卖出事件日期复核 T+1；
- [x] 由 `seats` 聚合总账户；
- [x] 保持 snapshot last/history 路径并加入 schema/epoch/source fingerprint；
- [x] seat/position 派生失败时 fail-closed，不更新 last/history；
- [x] 实现并测试 `earliest_open_lot_date_then_symbol_v1`；
- [x] 同步 reducer/schema 单元测试、集成测试和契约文档；
- [x] 将不变量迁入 reducer/health 后，删除
  `account_reconciliation_service.py`、包导出和专属测试；

验收：同输入必须得到确定性相同输出；现金、股数、lots、席位聚合无差异。价格不可重建字段单独
标记，不允许用假价格使比较通过；旧 seat ledger 构建异常样本必须 fail-closed；统一 snapshot
与旧 seat ledger 的 position key 顺序、lot 顺序逐日 diff 为 0。

### 阶段 2：删除 fallback 与 reset seed（已完成）

- [x] 删除 paper/cash-only/seat-repair fallback；
- [x] 无事件日期改为 epoch + events 重放；
- [x] reset 直接由 epoch 生成空仓四席 snapshot；
- [x] 停止生成 `reset_seed_account_config.json` 和正式 reset seed paper；
- [x] 缺数据路径改成明确 error/reason；
- [x] 同步 reset、评估入口、质量门禁和测试；
- [x] 已删除无消费者的 fallback helper、专属测试和 current 旧生成物。

验收：全仓检索不存在正式账户 paper seed/fallback/repair 调用；reset 后仅靠 epoch 即可生成 20 万
空仓和四席各 5 万；停止生成 `reset_seed_account_config.json` 和正式 reset seed paper 后，确认无
生产者、消费者和文档引用，再在本阶段删除 current 生成物。

### 阶段 3：消费者切换到统一 snapshot（主体已完成）

- [x] 交易计划页面读取统一字段；
- [x] `scheduler_trader_plan_export` 只接受 reducer 产出的 snapshot/account_config；
- [x] 计划生成、team budget、exposure、distribution risk 改读统一 snapshot；
- [x] context hub/manifest 索引改为统一 snapshot；
- [x] 主要 diagnostics 和离线评估已迁移到统一 snapshot；剩余旧测试夹具继续同步中；
- [x] 保持 paper 反馈、离线评估等研究报告独立，不把它们改造成账户消费者。
- [x] 页面分开展示选股数据日、正式计划日和账户状态日，并使用各自真实来源；
- [x] 每迁移一组消费者，同步对应契约、页面说明和测试，并删除该组无消费者的兼容读取代码。

验收：生产代码中 `seat_ledger_last_path` 直接消费者为 0；页面与计划对同一日期显示相同现金、
持股和席位事实。

### 阶段 4：研究、回放和 RL 迁移（完成）

- [x] production-aligned replay 输出统一 snapshot history；
- [x] 可写 compare/sandbox 改为显式隔离 root；只读正式 compare 改为明确 read-only loader，
  禁止缺 root 时调用默认会落盘的 snapshot build；
- [x] RL history loader 读取统一 snapshot 内的 seats；
- [x] 对现有冻结研究样本做同输入差异验证；
- [x] 确认训练特征维度、字段语义、版本和产物未变化；
- [x] 研究缺隔离 root 时 fail-closed，不回退正式 root；并拒绝解析后落入正式 accounting 的路径。
- [x] 研究 root 必须先 `resolve()`；若等于正式 accounting、位于其内部，或通过链接解析到正式
  accounting，必须拒绝写入；
- [x] 对每个历史日比较 `seats.<seat>.positions` key 顺序和 lots 顺序；
- [x] 保留 `earliest_open_lot_date_then_symbol_v1` 常量及 replay fingerprint 输入；同一新 schema
  输入重复运行 fingerprint 必须稳定，schema/账户内容变化必须产生新 fingerprint 并使旧缓存失效；
- [x] 迁移前后对照 RL observation、trajectory、特征 shape/value，而不是为保留旧 fingerprint
  排除新 `seats` 内容；
- [x] 同步研究入口文档、RL 输入契约和回放/指纹测试。

验收：正式与至少一个 research lane 并行重放结果独立；正式 accounting 文件 hash 在研究运行前后
不变；RL 契约与代表性训练输入测试通过。

### 阶段 5：剩余旧模块和生成物安全退役（完成）

- [x] 删除 `zservices/accounting/seat_ledger_service.py`；
- [x] 删除 `zservices/accounting/account_reconciliation_service.py`；
- [x] 清理 `zservices/accounting/__init__.py` 导出和 DI 注册；
- [x] 删除只验证旧独立 seat ledger/reconciliation 的测试；不变量已迁入 reducer/health 测试；
- [x] 停止生成并删除 current `seat_ledger_last.json` 和 `seat_ledger_history/`；
- [x] 停止生成并删除 `reset_seed_account_config.json`；
- [x] reset archive 内历史文件保留，只作为 historical evidence，不作为消费者输入；
- [x] 更新 README、reset how-to、evaluation entrypoints、quality gates、context manifest；
- [x] 移除所有指向已删除文件的页面提示、日志提示和文档契约。

阶段 5 只处理必须等待全部消费者迁完的跨链资产。阶段 2/3 已确认无消费者的 helper、兼容读取
和 current 生成物必须在对应阶段及时删除，不能全部推迟到阶段 5。

验收：全仓生产消费者为 0、文档引用为 0、生成器为 0、调度器不再产生旧文件，之后才允许物理
删除。不得仅凭文件名或“看起来没用”删除。

### 阶段 6：最终验收与本文退役（完成）

- [x] Docker/app 定向 ruff、mypy、unit、integration、e2e 通过；全仓 ruff 仅剩既有基线问题，未由本次改动引入；
- [x] Docker/app accounting health 为 `status=ok`，唯一 warning 为 `account_events_empty`；
- [x] 隔离账户场景覆盖 reset、买入、T+1 锁定/次日卖出、入金/出金和四席守恒；
- [x] 重复事件、计划 hash 冲突、跨日缺口、异常行情和研究 root 隔离有回归保护；
- [x] 页面 readout 与 snapshot 字段逐项一致，三个日期来源分开；
- [x] 正式 epoch/events 与 RL registry/selector 资产在研究测试前后保持不变；
- [x] `git diff --check` 通过；
- [x] 本文完成后移入 `docs/archive/fix-zhang.md`；README 保留现行架构入口。

## 7. 安全删除清单与门槛

| 候选 | 删除前必须满足 | 最终动作 |
|---|---|---|
| `seat_ledger_service.py` | 生产/研究消费者均为 0；不变量测试已迁移 | 物理删除 |
| `account_reconciliation_service.py` | health 只调用统一 reducer；无 DI/工具消费者 | 物理删除 |
| `seat_ledger_last.json` | scheduler 不再生成；页面/计划/manifest 不读取 | 删除 current |
| `seat_ledger_history/` | RL/replay/compare 已迁移统一 history | 删除 current；archive 保留 |
| `reset_seed_account_config.json` | reset 直接调用 reducer；无消费者 | 删除 current 并停产 |
| reset seed `paper_trading_last.json` | 正式账户无 paper 初始化代码 | 删除 seed 职责；正常 paper 报告保留 |
| snapshot fallback/repair helpers | 所有合法场景由 reducer 覆盖 | 删除代码和专属测试 |
| 旧迁移/临时诊断产物 | 无生产/研究消费者、无文档引用 | 用户授权范围内物理删除 |

删除前统一执行：

1. `git ls-files` 确认追踪状态；
2. `rg` 检查代码、测试、配置、调度、UI 和文档消费者；
3. 检查 runtime producer 是否仍会再生成；
4. Docker 回归；
5. 使用 `apply_patch` 删除明确文件；
6. 再次检索悬空引用和孤立生成物。

删除节奏：候选在某阶段达到条件后就在该阶段删除并验证，不允许因为“最终还有清理阶段”而
长期保留。跨阶段仍需兼容的文件必须记录尚存消费者和预计删除阶段。

## 8. 测试与业务验收

### 8.1 核心不变量

- 总现金 = 四席现金 + 显式未分配现金；新 epoch 默认未分配现金为 0；
- 总持股 = 各席 lots 合计；
- sellable + locked = shares；
- 买入：现金减少成交额和费用，增加同席当日 locked lot；
- 卖出：只减少同席可卖 lot，现金增加成交额并扣费用；
- 入金四席等额增加；出金按事件前席位现金比例扣减；
- 市值 = 股数乘唯一估值价格；总资产 = 现金 + 市值；
- 同一事件重复写不改变状态；同 ID 不同内容失败；
- 同执行槽只有一个 plan hash 和一个 receipt；
- 重放任意日期结果与对应 history 完全一致；
- 同一输入下席位 positions/lots 顺序符合 `earliest_open_lot_date_then_symbol_v1`。

### 8.2 必测反例

- 计划有订单但 schema 错误；
- owner 与 seat 不一致；
- `NaN/Infinity`；
- 买入超过席位现金；
- 卖出超过同席可卖股数；
- T 日买入在 T 日卖出；
- final 被改写；
- 空计划和全拒单；
- scheduler 停机造成跨日执行缺口；
- 当日行情未就绪；
- 研究 root 缺失；
- 研究运行误指正式 root；
- reset 后没有任何事件；
- 多次连续无交易日；
- seat 派生异常不得产生新的 `status=ok` snapshot；
- 选股数据日、正式计划日、账户状态日不同但均合法时，页面不得误报账户错乱。

### 8.3 Docker 验证口径

正式验收只能在 `app` 容器：

```text
docker compose exec -T app sh -lc "cd /app && <command>"
```

长回放如确需运行，先说明范围、时长、状态影响和通过标准，并优先使用
`scheduler_iofast`；本迁移默认先用固定小样本和代表性隔离 replay，不以长跑替代单元与集成测试。

## 9. 数据保护红线

- 任何阶段都不得改写或删除 `account_events.jsonl`；
- 不得删除 reset archive、RL training runs、模型 registry、serving/current 或研究冻结证据；
- 正式账户异常时停止计划导出，保留 events 原文并输出 no-write 诊断；
- 禁止自动修账、自动换源或自动重置账户。

## 10. 复杂度预算与停止条件

本次迁移成功不是“测试更多”，而是结构减少：

- 正式账户事实文件仍为 2 类：epoch + events；
- 正式账户派生 current/history 只保留 snapshot 一类；
- 正式账户 reducer 只有一个；
- 独立 seat ledger producer 和 reconciliation producer 删除；
- paper 不再承担任何正式账户职责；
- snapshot 服务删除 fallback/repair 分支；
- 页面和正式计划读取同一 snapshot。
- 页面不再用单一“计划日”混合表达选股日期、formal plan 日期与账户日期。

禁止为了迁移新增：第二套账本、第二个 current、额外 manifest、长期迁移门禁、自动修复器、
fallback 开关或一次性脚本。临时 no-write 比较优先使用现有 Python/pytest 能力；若确需临时文件，
必须注明删除阶段并在本方案完成前退役。

出现以下任一情况必须暂停：

- 说不清某字段唯一来源；
- 新旧 reducer 对现金、股数、lots 或席位归属有差异；
- RL/回放需要依赖将删除但尚未迁移的 seat history；
- 正式与研究路径可能指向同一可写目录；
- 方案开始增加而不是减少长期模块或产物；
- 为通过测试需要恢复 fallback 或扭曲真实账户语义。

## 11. 当前完成情况

截至 2026-08-12：

- [x] 已确认过度复杂的主要来源；
- [x] 已确认复用现有 snapshot 路径，不新增 `account_state_last.json`；
- [x] 已完成生产者、正式消费者、研究/回放/RL 消费者初步检索；
- [x] 已确定禁止 fallback 和明确告警原则；
- [x] 已列出模块与生成物安全退役条件；
- [x] 已建立本实施文档；
- [x] 已完成阶段 1 reducer/schema、阶段 2 fallback/reset seed、阶段 3 正式消费者主体迁移；
- [x] 已完成阶段 4 研究、回放和 RL 主链迁移；
- [x] 已删除 `account_reconciliation_service.py`、`seat_ledger_service.py` 及专属测试；
- [x] 已删除 current `seat_ledger_last.json`、`seat_ledger_history` 内容、`reset_seed_account_config.json` 和临时评审文件；
- [x] 已完成相关测试夹具、诊断命名和文档同步；无生产 seat ledger 消费者；
- [x] 已完成 Docker 定向验收、账户健康检查和正式/研究隔离 hash 复核；
- [x] 已按完成后收口原则准备归档本实施文档；长期规则保留在 README、PROJECT_CONTRACTS 和 how-to。
