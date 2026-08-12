# 文件路径：fix-zhang.md
# 文件名：fix-zhang.md
# 文件职责：正式模拟账户简化实施方案，约束账户事实、消费者迁移、失败语义、验证和旧资产安全退役。

# 正式模拟账户简化实施方案

> 状态：实施方案已确定，代码简化尚未开始。
> 建立日期：2026-08-12。
> 现行契约：实施期间仍以 `DESIGN.md`、`AGENTS.md`、README 和
> `docs/architecture/PROJECT_CONTRACTS.md` 为准；若本方案与其冲突，先暂停并修订契约。
> 退出条件：全部实施、验证和旧资产退役完成后，将本文压缩为完成记录并移入
> `docs/archive/`，不得长期作为第二份正式契约。

## 1. 结论与业务目标

当前系统已经能把正式计划按 T+1 模拟执行并重放账户，但账户核心明显过于复杂。
复杂度主要来自同一账户状态被拆成多份派生文件、多条 fallback/repair 路径，以及多个
模块分别重建现金、持仓和席位状态。此前发现的漏执行、席位现金不守恒、跨席自动调拨、
研究链可能接触正式账户等问题，均与这种分散结构有关。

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
  cash / deployable_cash
  positions.{symbol}: shares / sellable / locked / avg_cost / lots
source_event_count / source_events_sha256
valuation_source / valuation_as_of_date
```

总账户字段必须由 `seats` 和 lots 聚合而来，不能另算一套再尝试对账。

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
- 禁止研究目录缺账户时读取正式账户补齐；
- 禁止行情缺失时使用 paper/report 中的价格伪装正式估值。

### 3.3 不属于 fallback 的确定性规则

以下是账户语义，不是降级：

- 无新事件的下一交易日，使用 epoch + 截至该日的全部 events 重放，数量和现金自然不变；
- 非交易日不执行订单；
- reset 日以 epoch.initial_capital 直接得到空仓账户和四席等额现金；
- 当日估值价格固定使用契约指定的正式 close 数据；当日 close 未就绪时状态为
  `valuation_not_ready`，不得生成依赖当日总资产的新正式计划。

### 3.4 告警要求

错误必须至少包含：错误码、目标日期、epoch、输入路径、缺失/冲突字段和建议动作。关键错误：

- `account_epoch_missing_or_invalid`；
- `account_event_invalid`；
- `account_event_time_out_of_order`；
- `account_execution_slot_missing`；
- `account_execution_plan_hash_conflict`；
- `account_seat_cash_negative`；
- `account_seat_oversell`；
- `account_valuation_not_ready`；
- `account_snapshot_replay_mismatch`；
- `research_account_root_missing`。

告警只解释事实，不自动修复账本，不自动切换来源。

## 4. 当前结构与影响面调研

### 4.1 已确认代码规模

| 文件 | 当前约行数 | 当前职责 | 目标处理 |
|---|---:|---|---|
| `account_ledger.py` | 245 | 事件规范化、锁、幂等、原子追加 | 保留并收窄 |
| `account_snapshot_service.py` | 1283 | 重放、估值、fallback、repair、落盘、account_config | 重写式收缩，保留文件与 DI 入口 |
| `seat_ledger_service.py` | 342 | 从 snapshot 再生成席位视图 | 迁移后删除 |
| `account_reconciliation_service.py` | 171 | 另一条账户对账/重建路径 | 合并到统一 reducer/health 后删除 |
| `trading_account_reset_service.py` | 253 | 归档、epoch、paper seed、snapshot seed | 删除 seed 逻辑并收缩 |
| `formal_daily_execution_service.py` | 319 | final-only T+1 执行和事件写入 | 保留 |
| `named_seat_order_execution.py` | 366 | 纯撮合和 T+1/现金限制 | 保留，禁止落盘 |
| `accounting_health_check.py` | 592 | 多路径重放和派生物比较 | 复用 reducer 后显著收缩 |

### 4.2 当前生产者

- `formal_daily_execution_service.py`：产生正式 fill 与 execution receipt；
- `scheduler_trading_account_cash_event.py`：产生 deposit/withdraw；
- `trading_account_reset_service.py`：产生 epoch 并归档旧账户；
- `AccountSnapshotService`：产生 account snapshot 与 seat ledger；
- `SeatLedgerService`：产生独立 seat ledger；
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

### 4.4 研究、回放和 RL 消费者

- `production_aligned_replay_service.py`；
- `production_aligned_replay_account_timeline.py`；
- `held_action_replay_sandbox_service.py`；
- `phase0/max_position_size/position_sizing_mode` compare；
- `team_gate_long_window_compare_service.py`；
- `rl_training_runtime_eval_flow_helpers.py`；
- 多个 diagnostics 和 research 工具。

这些消费者依赖 `account_snapshot_history`，部分还依赖 `seat_ledger_history`。因此必须先让统一
snapshot 内嵌 seats，再逐个迁移；不得先删除历史目录。

### 4.5 页面实际需要

交易计划页当前直接读取 `account_snapshot_last.json`，需要：

- `as_of_date/status`；
- `cash/current_portfolio_value`；
- `positions` 中的 shares、avg_cost、sellable_shares 和 owner。

页面不需要独立 seat ledger 文件。独立 seat ledger 主要由计划生成和预算消费者读取，可迁移到
snapshot 内的 `seats`。

### 4.6 本次操作分类

这是高风险跨模块迁移：修改正式资金、仓位、latest/history schema 和正式消费者。必须契约先行、
分阶段、每阶段 Docker 验证，任何阶段不得同时存在两个可写正式账户 producer。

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

### 阶段 0：冻结与基线（未开始）

- [ ] 更新 `PROJECT_CONTRACTS.md`，把本文目标结构写成正式契约；
- [ ] 生成 no-write 消费者清单，逐项标记正式/研究/历史；
- [ ] 保存当前新 epoch 的只读健康报告和关键字段摘要；
- [ ] 确认 reset archive 可恢复；
- [ ] 禁止实施期间新增账户字段、fallback 或第二个 reducer。

验收：消费者、生产者、数据路径、回滚路径全部可回答。

### 阶段 1：统一 reducer 与 schema（未开始）

- [ ] 在 `account_snapshot_service.py` 内定义 TypedDict/dataclass 边界；
- [ ] 实现纯 `reduce`，覆盖现金、持仓、成本、lots、T+1 和四席；
- [ ] 由 `seats` 聚合总账户，保证只有一套计算；
- [ ] 实现纯估值步骤；
- [ ] 保持现有 snapshot last/history 路径；
- [ ] 新旧实现对当前新 epoch、受控样本和 archive 样本执行 no-write 差异比较。

验收：同输入必须得到确定性相同输出；现金、股数、lots、席位聚合无差异。价格不可重建字段单独
标记，不允许用假价格使比较通过。

### 阶段 2：删除 fallback 与 reset seed（未开始）

- [ ] 删除 `_try_build_snapshot_from_paper_trading`；
- [ ] 删除 `_try_build_snapshot_from_latest_cash_only_snapshot`；
- [ ] 删除“缺席位现金后从旧 snapshot repair”逻辑；
- [ ] 把无事件日期改为 epoch + events 的正常重放；
- [ ] reset 直接写 epoch，并调用 reducer 生成 reset 日 snapshot；
- [ ] 停止生成 `reset_seed_account_config.json`；
- [ ] 停止为正式账户初始化生成 seed `paper_trading_last.json`；
- [ ] 所有缺数据路径改成明确 error/reason 和调度任务失败。

验收：全仓检索不存在正式账户 paper seed/fallback/repair 调用；reset 后仅靠 epoch 即可生成 20 万
空仓和四席各 5 万。

### 阶段 3：消费者切换到统一 snapshot（未开始）

- [ ] 交易计划页面读取统一字段；
- [ ] `scheduler_trader_plan_export` 只接受 reducer 产出的 snapshot/account_config；
- [ ] 计划生成的席位输入改读 `snapshot.seats`；
- [ ] team budget、exposure、distribution risk 改读统一 snapshot；
- [ ] context hub/manifest 索引改为统一 snapshot；
- [ ] diagnostics 改读统一 snapshot，不再要求 seat ledger；
- [ ] 保持 paper 反馈、离线评估等研究报告独立，不把它们改造成账户消费者。

验收：生产代码中 `seat_ledger_last_path` 直接消费者为 0；页面与计划对同一日期显示相同现金、
持股和席位事实。

### 阶段 4：研究、回放和 RL 迁移（未开始）

- [ ] production-aligned replay 输出统一 snapshot history；
- [ ] compare/sandbox 改为显式隔离 root；
- [ ] RL history loader 读取统一 snapshot 内的 seats；
- [ ] 对现有冻结研究样本做同输入差异验证；
- [ ] 确认训练特征维度、字段语义、版本和产物未变化；
- [ ] 研究缺隔离 root 时 fail-closed，不回退正式 root。

验收：正式与至少一个 research lane 并行重放结果独立；正式 accounting 文件 hash 在研究运行前后
不变；RL 契约与代表性训练输入测试通过。

### 阶段 5：旧模块和生成物安全退役（未开始）

- [ ] 删除 `zservices/accounting/seat_ledger_service.py`；
- [ ] 删除 `zservices/accounting/account_reconciliation_service.py`；
- [ ] 清理 `zservices/accounting/__init__.py` 导出和 DI 注册；
- [ ] 删除只验证旧独立 seat ledger/reconciliation 的测试；有价值不变量迁入 reducer 测试；
- [ ] 停止生成 `seat_ledger_last.json` 和 `seat_ledger_history/`；
- [ ] 停止生成 `reset_seed_account_config.json`；
- [ ] 删除 current 目录中的上述旧生成物；
- [ ] reset archive 内历史文件保留，只作为 historical evidence，不作为消费者输入；
- [ ] 更新 README、reset how-to、evaluation entrypoints、quality gates、context manifest；
- [ ] 移除所有指向已删除文件的页面提示、日志提示和文档契约。

验收：全仓生产消费者为 0、文档引用为 0、生成器为 0、调度器不再产生旧文件，之后才允许物理
删除。不得仅凭文件名或“看起来没用”删除。

### 阶段 6：最终验收与本文退役（未开始）

- [ ] Docker/app 执行 ruff、mypy、unit、integration、e2e；
- [ ] Docker/app 执行 accounting health；
- [ ] reset -> 空仓 -> 买入 -> T+1 锁定 -> 次日可卖 -> 卖出 -> 出入金完整场景；
- [ ] 零成交 receipt、重复执行、计划 hash 冲突、跨日缺口、异常行情全部验证；
- [ ] 页面 readout 与 snapshot 字段逐项一致；
- [ ] 正式账户在研究/RL 回放前后 hash 不变；
- [ ] `git diff --check`；
- [ ] 将本文压缩为完成事实并移入 `docs/archive/fix-zhang.md`；
- [ ] README 只保留现行简洁架构入口。

## 7. 安全删除清单与门槛

| 候选 | 删除前必须满足 | 回滚来源 | 最终动作 |
|---|---|---|---|
| `seat_ledger_service.py` | 生产/研究消费者均为 0；不变量测试已迁移 | Git + reset archive | 物理删除 |
| `account_reconciliation_service.py` | health 只调用统一 reducer；无 DI/工具消费者 | Git | 物理删除 |
| `seat_ledger_last.json` | scheduler 不再生成；页面/计划/manifest 不读取 | reducer 可从 events 重建 | 删除 current |
| `seat_ledger_history/` | RL/replay/compare 已迁移统一 history | reset archive + Git 代码 | 删除 current；archive 保留 |
| `reset_seed_account_config.json` | reset 直接调用 reducer；无消费者 | epoch 可重建 | 删除 current 并停产 |
| reset seed `paper_trading_last.json` | 正式账户无 paper 初始化代码 | epoch 可重建 | 删除 seed 职责；正常 paper 报告保留 |
| snapshot fallback/repair helpers | 所有合法场景由 reducer 覆盖 | Git | 删除代码和专属测试 |
| 旧迁移/临时诊断产物 | 无生产/研究消费者、无文档引用 | Git 或 reset archive | 用户授权范围内物理删除 |

删除前统一执行：

1. `git ls-files` 确认追踪状态；
2. `rg` 检查代码、测试、配置、调度、UI 和文档消费者；
3. 检查 runtime producer 是否仍会再生成；
4. 确认关键历史是否在 reset archive；
5. Docker 回归；
6. 使用 `apply_patch` 删除明确文件；
7. 再次检索悬空引用和孤立生成物。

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
- 重放任意日期结果与对应 history 完全一致。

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
- 多次连续无交易日。

### 8.3 Docker 验证口径

正式验收只能在 `app` 容器：

```text
docker compose exec -T app sh -lc "cd /app && <command>"
```

长回放如确需运行，先说明范围、时长、状态影响和通过标准，并优先使用
`scheduler_iofast`；本迁移默认先用固定小样本和代表性隔离 replay，不以长跑替代单元与集成测试。

## 9. 回滚策略

每阶段只迁移一类职责，不混合删除：

- 阶段 1-2 失败：不切消费者，恢复旧 producer；
- 阶段 3 失败：消费者回到旧只读路径，账本不回滚；
- 阶段 4 失败：仅回退研究消费者，正式链保持不变；
- 阶段 5 删除前建立可恢复边界；删除后优先从 Git 恢复代码，从 epoch/events 重建 current；
- 任何阶段都不得改写或删除 `account_events.jsonl`；
- 任何阶段都不得删除 reset archive、RL training runs、模型 registry、serving/current 或研究冻结证据。

正式账户数据发生异常时立即停止计划导出，保留 events 原文，输出 no-write 诊断；禁止自动修账、
自动换源或重置账户。

## 10. 复杂度预算与停止条件

本次迁移成功不是“测试更多”，而是结构减少：

- 正式账户事实文件仍为 2 类：epoch + events；
- 正式账户派生 current/history 只保留 snapshot 一类；
- 正式账户 reducer 只有一个；
- 独立 seat ledger producer 和 reconciliation producer 删除；
- paper 不再承担任何正式账户职责；
- snapshot 服务删除 fallback/repair 分支；
- 页面和正式计划读取同一 snapshot。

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
- [ ] 尚未修改本轮简化代码；
- [ ] 尚未删除任何本轮候选代码或 runtime 产物；
- [ ] 尚未执行消费者迁移和最终 Docker 验收。

下一执行动作固定为阶段 0：先把目标架构同步进正式契约并生成完整消费者清单，然后实施唯一
reducer。不得跳过消费者迁移直接删除 seat ledger，也不得继续给旧 fallback 增加护栏。
