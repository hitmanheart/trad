# 文件路径：docs/architecture/FORMAL_DAILY_EXECUTION_MIGRATION.md
# 文件名：FORMAL_DAILY_EXECUTION_MIGRATION.md
# 文件职责：定义正式交易计划从整窗 paper 回放写账迁移到单日增量模拟执行的目标架构、实施步骤、验证与回滚边界。

# 正式交易计划单日增量执行迁移

## 1. 业务目标

本项目没有券商实盘成交接口。正式交易事实由系统把唯一的团队正式计划按约定的 T+1 开盘规则模拟执行后写入正式账户账本。

本迁移要保证：

- D 日唯一正式计划 `reports/trader_plans/D/trading_plan_final.json` 只在 D+1 执行一次；
- 执行起点只来自 D 日正式账户状态；
- 成功模拟成交写入唯一正式账本 `account_events.jsonl`；
- 正式现金、持仓和席位状态可由 `account_epoch + account_events` 重建；
- 研究、compare、整窗 paper 回放使用隔离账户与输出，永不改正式账本；
- 历史计划文件后续被重生成或代码语义变化时，不得反向改变已发生的正式交易。

## 2. 当前问题

当前 scheduler 先使用正式 `account_snapshot/seat_ledger` 生成计划，随后却调用整窗 `paper_trading_last` 从 epoch 初始资金和空仓重新回放全部历史计划，并允许该独立钱包把成功 fill 写入正式账本。

因此同一份正式计划被两个账户状态解释：

- 计划生成账户：正式 `account_events -> account_snapshot -> seat_ledger`；
- 走账执行账户：整窗 paper 自己从 epoch 重算的组合。

2026-08-10 计划的可复现实例：正式 trend 席位现金为 `38330.45856`，并持有 `300433.SZ` 100 股；整窗 paper 在 2026-08-11 执行前却只有 `1112.3642` 现金且没有该持仓，导致卖出 `300433.SZ`、买入闰土股份 `002440.SZ`、买入米奥会展 `300795.SZ` 被错误拒绝。

当前健康检查能证明账本内部算术可重放，但不能证明每个正式计划都以前一日正式账户正确执行。

## 3. 目标职责

### 3.1 正式耐久事实

- `account_epoch.json`：账户纪元、起始日和初始资金；
- `account_events.jsonl`：正式模拟成交和出入金的唯一事件账本。

### 3.2 正式派生读模型

- `account_snapshot_last/history`：从 epoch、events 和行情派生的总账户读板；
- `seat_ledger_last/history`：从同一事实链派生的四席现金、持仓归属和 T+1 lot 读板。

二者可重建，不得反向修改事件账本，也不得互相形成循环事实来源。

### 3.3 正式执行

正式单日执行固定为：

```text
D 日 account snapshot/seat projection
  -> D 日 trading_plan_final.json（final-only）
  -> D+1 开盘按 orders 单日执行一次
  -> 成功 fill 追加 account_events
  -> 重建 D+1 snapshot/seat projection
  -> 供 D+1 正式计划消费
```

执行必须记录并校验：

- `epoch_id`；
- `plan_date` 与 `execution_date`；
- canonical final 计划路径和内容哈希；
- `source_scope=official_team_plan`；
- 稳定事件 ID；
- 执行前正式账户日期或快照证据；
- filled/rejected 结果及明确原因。

相同计划身份重复执行必须幂等；相同身份但内容哈希变化必须 fail-closed。

### 3.4 研究与整窗回放

- 允许复用纯执行计算引擎；
- 必须使用独立 plan root、account root、output root 和 run identity；
- 默认且强制不写正式 `account_events.jsonl`；
- `paper_trading_last.json` 只作为可重建的执行健康/整窗回放监控报告，不是正式钱包，也不决定正式成交。

## 4. 实施步骤

1. 契约收口
   - 删除“整窗 official paper 回放允许写正式账本”的契约；
   - 正式执行只允许 `resolve_current_formal_team_plan_path`，禁止回退 baseline/default；
   - 明确一份计划只能由单日执行入口消费一次。

2. 单日执行服务
   - 复用 `execute_named_seat_orders_at_open` 的开盘价格、停牌、涨跌停、资金、持仓和费用语义；
   - 输入为昨日正式 snapshot/seat facts 与昨日 final orders；
   - 输出为当日 filled/rejected 事实；
   - 只通过 `AccountLedger.append_event()` 写成功 fill。

3. scheduler 接线
   - 在生成 D 日计划前，先检查并执行最近应执行但尚未入账的 D-1 final；
   - 执行成功后物化 D 日账户快照，再生成 D 日计划；
   - 移除整窗 paper 回放的正式账本写权限；
   - paper 刷新失败不得改变正式账户，但应保留监控状态。

4. 派生链收口
   - reset 初始快照直接由 `account_epoch` 生成；
   - 移除后续 snapshot 对 paper 回放末态的依赖；
   - 移除 snapshot 从旧 seat ledger 回填正式现金/持仓的循环依赖；
   - seat ledger 保留为当前必要派生读模型，不在本轮强行合入 snapshot。

5. 历史 no-write 审计
   - 从当前 epoch 起，按每日冻结 final、前一日正式状态做逐日重算；
   - 比较计划哈希、应执行订单、现有 events、现金、持仓和席位 lot；
   - 输出差异，不直接修改正式账本；
   - 若历史 final 已被覆盖，标记为不可证明，不用当前文件冒充原始计划。

6. 正式账本修复
   - 仅在 no-write 报告确认范围并取得用户确认后执行；
   - 先备份 epoch、events、snapshot、seat ledger 和相关计划身份；
   - 受控重建或修正事件账本；
   - 重建所有派生快照并运行健康、连续性和计划执行覆盖检查。

7. 退役与清理
   - 只有在消费者检索、测试和 Docker 验证证明无正式依赖后，才删除旧整窗写账适配器、兼容开关或误导性生成物；
   - 删除前列出精确路径、Git 状态、消费者和回滚备份；
   - 研究历史报告若仍有审计价值则归档或保留，不以“简化”为理由批量删除。

## 5. No-write 逐日审计脚本规格

审计脚本是只读证据工具，不是修复工具。建议入口：

```text
python tools/diagnostics/audit_formal_daily_execution.py \
  --start-date 2026-06-18 \
  --end-date 2026-08-11 \
  --plan-root reports/trader_plans \
  --account-root runtime_data/accounting \
  --output-path runtime_data/tmp/formal_daily_execution_audit_last.json \
  --no-write
```

### 5.1 输入

- `account_epoch.json`；
- `account_events.jsonl`；
- `account_snapshot_history/*`、`seat_ledger_history/*`；
- 指定日期的 `trading_plan_final.json`；
- 与执行日对应的开盘、停牌、涨跌停行情快照；
- 正式执行语义版本和计划内容 SHA256。

脚本不得读取 global `paper_trading_last.json` 作为正式账户初态；它最多作为独立对照证据，并必须标记 `evidence_only`。

### 5.2 每日执行算法

对每个执行日 D：

1. 找到前一交易日 P，读取 P 日 final-only 计划；缺失或只能找到 baseline/default 时标记 `unverifiable`，不猜测订单。
2. 读取 P 日正式 snapshot/seat projection；状态不是 `ok` 时标记 `blocked`。
3. 在内存中调用与生产相同的 `execute_named_seat_orders_at_open`，执行 P 日 `trading_plan.orders` 到 D 日开盘；禁止写 events、snapshot、seat ledger、latest 或 history。
4. 将模拟结果与 D 日正式 `account_events` 按稳定身份匹配：epoch、plan_date、execution_date、plan_sha256、order identity、symbol、side、seat。
5. 在内存中重建预期 D 日现金、持仓、席位 lot，与正式 D 日 snapshot/seat ledger 对比。

### 5.3 输出结构

输出只允许写指定的临时审计路径，至少包含：

- `audit_version`、`generated_at`、`no_write=true`；
- `epoch_id`、`window_start`、`window_end`；
- `plan_identity`：path、sha256、是否 final-only、是否发生 mtime/内容漂移；
- `daily[]`：每个日期的订单数、预期 fills、实际 fills、漏记、错记、重复、拒绝原因、现金差、持仓差、seat差；
- `status` 分类：`matched`、`mismatch`、`unverifiable`、`blocked`；
- `repair_eligible`：只有输入完整、计划身份冻结、差异可由同一执行语义重现时才为 true；
- `forbidden_writes`：正式 events、snapshot、seat ledger、plan latest/history 必须列为 false。

### 5.4 差异分类

- `missing_fill`：预期成功 fill 不在正式事件；
- `unexpected_fill`：正式事件无法匹配指定 final 计划；
- `wrong_fill_price_or_quantity`：身份相同但成交字段不一致；
- `rejected_with_wrong_prior_state`：正式拒绝原因来自错误账户状态；
- `plan_missing`、`plan_not_final`、`plan_hash_unavailable`；
- `snapshot_missing_or_inconsistent`；
- `historical_plan_overwritten`：当前文件无法证明当时计划。

审计脚本不得把 `paper` 的拒单直接判为正式拒单；必须重新使用正式 prior snapshot 复算后再分类。

## 6. 外部 AI 评审包

交给其他 AI 评审时，必须同时提供：

- 本文档；
- `DESIGN.md`、`AGENTS.md` 中与数据、Docker、正式账本和删除有关的约束；
- 当前正式契约中账户 SSOT、订单 SSOT、RL/研究隔离章节；
- no-write 审计 JSON（不得只给 paper 报告）；
- 目标日期的 final 计划、prior snapshot、seat ledger 和事件差异摘要；
- 当前工作区 Git diff、容器验证结果和未决风险。

要求评审 AI 明确回答：

1. 是否仍存在第二套生产钱包或第二套计划 SSOT；
2. 单日执行是否只消费 final/orders，是否以前一日正式账户为初态；
3. 是否可能重复入账、跨日错位、T+1 穿透或计划被覆盖后反向改写历史；
4. paper、production-aligned replay、RL、offline eval 是否保持隔离；
5. 哪些日期可安全修复，哪些日期必须标记不可证明；
6. 删除任何脚本/产物前是否完成消费者和回滚证明。

评审 AI 不得直接修改正式账本、正式计划、latest/history/manifest 或删除文件。

### 6.1 必须提供的资料清单

#### A. 项目最高约束与正式契约

1. `DESIGN.md`
   - 用途：确认依赖方向、DI、正式主链和契约优先级。
2. `AGENTS.md`
   - 用途：确认高风险任务、Docker验证、数据就绪、删除和用户确认纪律。
3. `README.md`
   - 重点：正式计划入口、账户快照、paper/replay红线、T+1语义。
4. `docs/architecture/PROJECT_CONTRACTS.md`
   - 重点：正式订单SSOT、账户SSOT、paper/replay隔离、seat ledger、reset和调度规则。
5. `docs/architecture/TRADING_PLAN_RUNTIME_ENTRY_MATRIX.md`
   - 用途：确认 current formal、workflow-visible、research-only 计划文件边界。
6. 本文档 `docs/architecture/FORMAL_DAILY_EXECUTION_MIGRATION.md`
   - 用途：评审目标结构、实施步骤、停止条件和回滚边界。

#### B. 必须评审的生产代码

1. `zservices/trading/formal_daily_execution_service.py`
   - 新的正式单日T+1执行边界。
2. `zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py`
   - 检查执行昨日计划、物化今日账户、生成今日计划的时序，以及paper写账是否已关闭。
3. `zservices/trading/named_seat_order_execution.py`
   - 共用纯执行器；检查开盘价、停牌、涨跌停、现金、持仓、费用和订单顺序语义。
4. `zservices/accounting/account_ledger.py`
   - 检查正式事件append-only、锁、fsync、幂等和冲突处理。
5. `zservices/accounting/account_snapshot_service.py`
   - 检查epoch+events重建、paper seed兼容路径及是否读取旧seat ledger形成循环。
6. `zservices/accounting/seat_ledger_service.py`
   - 检查其是否保持派生读模型职责，而非第二账本。
7. `zservices/trading/trading_plan_generation_shared.py`
   - 重点检查`resolve_current_formal_team_plan_path`是否final-only。
8. `zservices/trading/trading_plan_offline_evaluation_service.py`
9. `zservices/trading/trading_plan_offline_evaluation_service_modules/trading_plan_offline_evaluation_service_report_generators.py`
   - 检查整窗paper/replay是否仍有写正式账本的路径或兼容开关。

#### C. 必须评审的诊断代码和结果

1. `tools/diagnostics/audit_formal_daily_execution.py`
   - V2 no-write逐日审计工具。
2. `runtime_data/tmp/formal_daily_execution_audit_last.json`
   - V2现场结果；只作为临时审计证据，不是正式SSOT。
3. `tools/checks/accounting_health_check.py`
   - 说明现有健康检查能证明账本内部可重放，但不能单独证明计划执行完整性。

#### D. 8月11日最小复现实例

1. `reports/trader_plans/2026-08-10/trading_plan_final.json`
   - 昨日唯一正式计划，包含8笔orders。
2. `runtime_data/accounting/account_snapshot_history/2026-08-10_account_snapshot.json`
   - 正式执行前总账户状态。
3. `runtime_data/accounting/seat_ledger_history/2026-08-10_seat_ledger.json`
   - 正式执行前四席现金、持仓和可卖数量。
4. `runtime_data/accounting/account_events.jsonl`
   - 评审时只读；重点筛选2026-08-11事件，不应整文件复制到外部不受控环境。
5. `runtime_data/paper_trading_last.json`
   - 仅用于证明旧整窗paper钱包与正式账户分叉；不得当作正式账户或历史修复基准。

该实例必须能复核：8月10日正式trend现金约`38330.46`并持有`300433.SZ`；以正式快照执行8月10日计划时，8月11日8笔订单应全部成交，而现有正式账本只记录3笔，漏记5笔。

#### E. 重置和历史修复证据

1. `runtime_data/accounting/account_epoch.json`
2. `cache/data/data_update_history/a38f7e4a-34e8-413d-86b1-916c0e952fd2.json`
   - 2026-06-05正式reset任务完成证据。
3. `runtime_data/accounting/backups/account_events_before_oversell_repair_20260708_092504.jsonl`
4. `runtime_data/accounting/backups/`与`manual_correction_backups/`中与7月7日至8日修复直接相关的manifest或备份清单。

这些材料只用于判断历史可证明性和修复边界，不授权恢复、覆盖或删除。

#### F. 测试和验证资料

至少提供以下测试文件或其Docker结果摘要：

- `tests/unit/zservices/accounting/test_account_ledger.py`
- `tests/unit/zservices/accounting/test_account_snapshot_service.py`
- `tests/unit/tools/test_accounting_health_check.py`
- `tests/tools/test_accounting_health_check.py`
- 正式scheduler plan export相关测试；
- named-seat T+1执行相关测试；
- production-aligned replay隔离测试；
- RL alignment/训练消费者契约测试。

评审资料必须明确区分：已通过、既有失败、尚未执行。不得用宿主机结果冒充Docker正式验证。

### 6.2 可选资料

只有评审提出明确问题时再补充，避免材料膨胀：

- `docs/howto/evaluation_entrypoints.md`；
- `docs/howto/trading_account_reset.md`；
- `docs/quality/quality_gates.md`；
- 相关scheduler task history；
- 指定日期的行情、涨跌停和停牌快照；
- production-aligned replay或fair25d的隔离账户示例。

### 6.3 不应作为评审依据的材料

- `trading_plan_default.json`、仅baseline计划或per-trader计划，不得替代current formal；
- research/compare/replay的组合末态，不得替代正式账户；
- 旧聊天结论、单次页面截图、文件mtime，不得单独证明历史计划身份；
- 当前健康检查`status=ok`，不得被解释为“所有正式计划均完整执行”；
- 当前磁盘上的历史final文件，若没有事件哈希或冻结归档绑定，不得自动视为当时原件。

## 9. 当前迁移状态

正式单日执行入口在发现既有 official 事件缺少 `source_plan_sha256` 等新审计身份时必须 fail-closed，并报告 `formal_daily_execution_history_reconciliation_required`。这是迁移期间的安全暂停，不是把旧事件默认为可继续追加的可信历史。

在完成当前 epoch 的 no-write 差异审计、保存旧账本精确备份并由人工确认修复范围前，不得强行打开正式单日写账。研究/回放和 RL 评估仍可在隔离 root 运行，但不得借此绕过正式迁移护栏。

`formal_daily_execution_audit_v2` 已在 Docker/app 对 `2026-06-18..2026-08-11` 运行：38 个执行日中 `matched=2 / mismatch=35 / blocked=1`。2026-08-11 可重复确认预期 8 笔、现有 3 笔，漏记 5 笔，包括卖出 `600188.SH / 300124.SZ / 300433.SZ` 和买入 `002440.SZ / 300795.SZ`。

V2 已在同一脚本内增加 exact slot、同订单价格漂移、数量差异、漏记、多记和 plan proof 分类，没有新增第二套审计工具。当前 37 个有计划证据的日期都因旧事件缺少 `source_plan_sha256` 被标记为 `unproven_current_file`，所以 `repair_eligible=0`。这意味着 V2 可以用于外部评审和定位故障，但仍不得自动重建历史；必须先找到冻结计划归档/任务侧哈希，或由人工明确确认采用当前 final 作为指定修复基准。

V2 差异分布显示：10 日只有同订单价格漂移；11 日同时存在漏记和价格漂移；其他日期还包含数量差异或计划外事件。这进一步反对“只补米奥和闰土”或“一键重算全部历史”。

## 10. 影响面

### 直接影响

- scheduler 正式计划导出顺序；
- 正式计划解析；
- T+1 模拟执行；
- account event 写入与幂等；
- account snapshot/seat ledger 物化；
- paper 执行报告的写账权限；
- 交易计划页和系统总览的账户口径。

### 间接影响

- paper feedback、profit-path、review case 和 cloud review 对 paper 报告的读取；
- 正式计划使用的账户输入、席位预算、Team Gate 和订单数量；
- 历史离线评估与正式执行归因。

### 不应受影响

- selector 与市场/股票数据生产；
- RL 模型训练、reward、observation、action、label、registry/current/serving；
- production-aligned replay、fair25d、compare 和研究回测的计算能力。

这些链路可以继续读取隔离回放证据，但不得读取新的单日正式执行入口作为研究账户，也不得写正式账本。若测试表明 RL 或研究消费者隐式依赖 global paper 钱包末态，应迁移到显式隔离输入，而不是保留生产脑裂。

## 11. 验证

### 单元与集成

- final-only：final 缺失时正式执行 fail-closed，不回退 baseline/default；
- prior snapshot：执行器确实使用 D 日正式现金、持仓、seat lot；
- single-day：只消费 D 日计划，不重放历史窗口；
- idempotency：重复任务不重复入账；
- content conflict：同计划身份哈希变化时阻断；
- T+1：买入 lot 当日锁定，后续交易日可卖；
- execution rules：停牌、涨跌停、现金、持仓、费用、先卖后买顺序；
- isolation：所有 research/compare/paper 整窗入口无法写正式 ledger；
- rebuild：epoch+events 可重建 snapshot 与 seat ledger。

### 现场回归

- 以 2026-08-10 正式账户和正式计划 no-write 执行 2026-08-11；
- 8 笔订单应按当前执行语义全部成功；
- trend 应卖出 `300433.SZ` 100 股、买入闰土 200 股和米奥 200 股，期末现金约 `35897.47`；
- 当日其余 5 笔订单也必须逐笔核对，禁止只补两只股票。

### Docker

- ruff、py_compile；
- 单日执行、ledger 幂等、snapshot/seat 重建测试；
- accounting health check；
- scheduler 针对性测试；
- paper/research 隔离回归；
- 必要的 RL/回放消费者契约测试，但不启动长训练或大规模回测。

## 12. 回滚与停止条件

- 代码发布前保留旧代码路径但关闭其正式写账权限，确保可回滚计算能力而不恢复错误入账；
- 任何正式数据修复前创建精确备份和 manifest；
- 若无法证明 prior snapshot、final plan identity、事件幂等或研究隔离，停止正式接线；
- 若 no-write 重算发现历史 final 已被覆盖且缺少原始哈希/归档，停止自动历史重建，转为人工确认可证明区间；
- 若 RL、Team Gate 或研究消费者被发现依赖 global paper 钱包末态，先迁移消费者，不以兼容为由继续让研究状态写正式账本。
